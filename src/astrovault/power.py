"""Power systems, readings, and load reporting.

Capacity and load are whole watts; voltage is tenths of a volt and
frequency milli-hertz, all exact integers. A reading may exceed
capacity — that is the overload the report exists to surface, so it is
recorded, never refused. Load share is floored basis points of
capacity (``share_bps``), so 2/3 load reads 6666 bps, and headroom is
``capacity - load`` watts, negative exactly when overloaded. The load
report judges each system's latest reading at or before ``--at`` and
is a partial answer (CLI exit 1) while any system is overloaded;
alerts stay telemetry-channel-bound, so overload does not fabricate a
channel alert. Systems with no reading are listed with null load and
counted separately rather than silently treated as unloaded.
"""

from __future__ import annotations

from astrovault import validation_text as vt
from astrovault import vocab_facilities as vfac
from astrovault.facility_common import (
    ReadingSpec,
    facility_shapes,
    insert_at_site,
    optional_at,
    optional_parent,
    parse_at,
    partial_report,
    reading_lister,
    reading_recorder,
    system_values,
    validate_system,
)
from astrovault.registry_shapes import inserter
from astrovault.store import Row, Store
from astrovault.validation_numbers import require_int, share_bps

_insert = inserter("power_systems", "power_system")
_record = reading_recorder(
    ReadingSpec(
        "power_readings",
        "power_reading",
        "power_systems",
        "power_system",
        "power_system_code",
        "recorded_at",
        "power.reading",
        "SELECT id FROM power_readings WHERE power_system_code = ? AND recorded_at = ?",
    )
)


def create_power_system(
    store: Store,
    *,
    actor: str,
    code: str,
    kind: str,
    site_code: str,
    capacity_watts: int,
    notes: str = "",
) -> Row:
    actor, code, site_code, kind = validate_system(actor, code, site_code, kind, vfac.POWER_KINDS)
    capacity = require_int(
        capacity_watts, "capacity_watts", minimum=1, maximum=vfac.POWER_MAX_CAPACITY_WATTS
    )
    values = system_values(code, notes, site_code=site_code, kind=kind, capacity_watts=capacity)
    return insert_at_site(store, _insert, values, actor, site_code, kind=kind)


get_power_system, list_power_systems, set_power_system_status = facility_shapes(
    "power_systems",
    "power_system",
    ("code", "kind"),
    filters=(("site_code", None), ("kind", vfac.POWER_KINDS)),
)


def record_power_reading(
    store: Store,
    *,
    actor: str,
    power_system_code: str,
    recorded_at: str,
    load_watts: int,
    voltage_tenths: int,
    frequency_milli_hz: int,
    notes: str = "",
) -> Row:
    actor = vt.require_actor(actor)
    power_system_code = vt.require_code(power_system_code, "power_system_code")
    at = parse_at(recorded_at, "recorded_at")
    values: dict[str, object] = {
        "load_watts": require_int(
            load_watts, "load_watts", minimum=0, maximum=vfac.POWER_MAX_LOAD_WATTS
        ),
        "voltage_tenths": require_int(
            voltage_tenths, "voltage_tenths", minimum=0, maximum=vfac.POWER_MAX_VOLTAGE_TENTHS
        ),
        "frequency_milli_hz": require_int(
            frequency_milli_hz,
            "frequency_milli_hz",
            minimum=0,
            maximum=vfac.POWER_MAX_FREQUENCY_MILLI_HZ,
        ),
        "notes": vt.optional_text(notes, "notes"),
    }
    row = _record(store, actor=actor, parent_code=power_system_code, at=at, values=values)
    system = get_power_system(store, power_system_code)
    row["capacity_watts"] = system["capacity_watts"]
    row["load_bps"] = share_bps(int(row["load_watts"]), int(system["capacity_watts"]))
    row["overloaded"] = int(row["load_watts"]) > int(system["capacity_watts"])
    return row


list_power_readings = reading_lister(
    "power_readings",
    "power_system_code",
    "power_systems",
    "power_system",
    at_column="recorded_at",
)


def power_load_rows(store: Store, *, site_code: str | None, at: str | None) -> list[Row]:
    """Latest reading per power system with load/headroom arithmetic.

    Shared by the load report and facility readiness so both judge the
    same numbers. ``at`` bounds readings to at-or-before that instant.
    """
    rows = store.query(
        "SELECT p.code AS power_system_code, p.site_code, p.kind, p.status, "
        "p.capacity_watts, r.recorded_at, r.load_watts, r.voltage_tenths, "
        "r.frequency_milli_hz FROM power_systems p "
        "LEFT JOIN (SELECT *, ROW_NUMBER() OVER "
        "(PARTITION BY power_system_code ORDER BY recorded_at DESC, id DESC) "
        "AS rank FROM power_readings "
        "WHERE (:at IS NULL OR recorded_at <= :at)) r "
        "ON r.power_system_code = p.code AND r.rank = 1 "
        "WHERE (:site_code IS NULL OR p.site_code = :site_code) ORDER BY p.code",
        {"site_code": site_code, "at": at},
    )
    for row in rows:
        load = row["load_watts"]
        row["load_bps"] = (
            share_bps(int(load), int(row["capacity_watts"])) if load is not None else None
        )
        row["headroom_watts"] = int(row["capacity_watts"]) - int(load) if load is not None else None
        row["overloaded"] = load is not None and int(load) > int(row["capacity_watts"])
    return rows


def power_load_report(
    store: Store,
    *,
    site_code: str | None = None,
    at: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, object]:
    """Load vs capacity per system; partial (exit 1) while overloaded."""
    site_code = optional_parent(store, site_code, "site_code", "sites", "site")
    moment = optional_at(at)
    rows = power_load_rows(store, site_code=site_code, at=moment)
    overloaded = [row for row in rows if row["overloaded"]]
    missing = [row for row in rows if row["load_watts"] is None]
    return partial_report(
        not overloaded,
        rows,
        limit,
        offset,
        site_code=site_code,
        at=moment,
        systems=len(rows),
        overloaded_count=len(overloaded),
        overloaded_systems=[str(row["power_system_code"]) for row in overloaded],
        without_reading_count=len(missing),
        total_capacity_watts=sum(int(row["capacity_watts"]) for row in rows),
        total_load_watts=sum(
            int(row["load_watts"]) for row in rows if row["load_watts"] is not None
        ),
    )
