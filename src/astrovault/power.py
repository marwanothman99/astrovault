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
from astrovault import vocab_facilities as vf
from astrovault.facility_common import latest_child_sql, optional_at, parse_at, record_reading
from astrovault.registry_common import page_bounds
from astrovault.registry_shapes import child_lister, entity_shapes, inserter
from astrovault.store import Row, Store
from astrovault.validation_numbers import require_int, share_bps

_insert = inserter("power_systems", "power_system")


def create_power_system(
    store: Store,
    *,
    actor: str,
    code: str,
    site_code: str,
    kind: str,
    capacity_watts: int,
    notes: str = "",
) -> Row:
    actor, code = vt.require_actor_code(actor, code)
    site_code = vt.require_code(site_code, "site_code")
    kind = vt.require_choice(kind, vf.POWER_KINDS, "kind")
    capacity = require_int(
        capacity_watts, "capacity_watts", minimum=1, maximum=vf.POWER_MAX_CAPACITY_WATTS
    )
    values: dict[str, object] = {
        "code": code,
        "site_code": site_code,
        "kind": kind,
        "capacity_watts": capacity,
        "status": "operational",
        "notes": vt.optional_text(notes, "notes"),
    }
    with store.transaction():
        store.fetch("sites", site_code, "site")
        return _insert(store, values, actor, site=site_code, kind=kind)


get_power_system, list_power_systems, set_power_system_status = entity_shapes(
    "power_systems",
    "power_system",
    vf.FACILITY_STATUSES,
    vf.FACILITY_TRANSITIONS,
    ("code", "kind"),
    filters=(("site_code", None), ("kind", vf.POWER_KINDS)),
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
            load_watts, "load_watts", minimum=0, maximum=vf.POWER_MAX_LOAD_WATTS
        ),
        "voltage_tenths": require_int(
            voltage_tenths, "voltage_tenths", minimum=0, maximum=vf.POWER_MAX_VOLTAGE_TENTHS
        ),
        "frequency_milli_hz": require_int(
            frequency_milli_hz,
            "frequency_milli_hz",
            minimum=0,
            maximum=vf.POWER_MAX_FREQUENCY_MILLI_HZ,
        ),
        "notes": vt.optional_text(notes, "notes"),
    }
    row = record_reading(
        store,
        actor=actor,
        table="power_readings",
        label="power_reading",
        parent_table="power_systems",
        parent_label="power_system",
        parent_column="power_system_code",
        parent_code=power_system_code,
        at_column="recorded_at",
        at=at,
        values=values,
        audit_action="power.reading",
    )
    system = get_power_system(store, power_system_code)
    row["capacity_watts"] = system["capacity_watts"]
    row["load_bps"] = share_bps(int(row["load_watts"]), int(system["capacity_watts"]))
    row["overloaded"] = int(row["load_watts"]) > int(system["capacity_watts"])
    return row


list_power_readings = child_lister(
    "power_readings",
    "recorded_at DESC, id DESC",
    (("power_system_code", None),),
    parent=("power_system_code", "power_systems", "power_system"),
)


def power_load_rows(store: Store, *, site_code: str | None, at: str | None) -> list[Row]:
    """Latest reading per power system with load/headroom arithmetic.

    Shared by the load report and facility readiness so both judge the
    same numbers. ``at`` bounds readings to at-or-before that instant.
    """
    rows = store.query(
        "SELECT p.code AS power_system_code, p.site_code, p.kind, p.status, "  # noqa: S608
        "p.capacity_watts, r.recorded_at, r.load_watts, r.voltage_tenths, "
        "r.frequency_milli_hz FROM power_systems p "
        f"LEFT JOIN ({latest_child_sql('power_readings', 'power_system_code', 'recorded_at')}) r "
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
    site_code = vt.optional_code(site_code, "site_code")
    if site_code is not None:
        store.fetch("sites", site_code, "site")
    moment = optional_at(at)
    limit, offset = page_bounds(limit, offset)
    rows = power_load_rows(store, site_code=site_code, at=moment)
    overloaded = [row for row in rows if row["overloaded"]]
    missing = [row for row in rows if row["load_watts"] is None]
    return {
        "ok": not overloaded,
        "site_code": site_code,
        "at": moment,
        "systems": len(rows),
        "overloaded_count": len(overloaded),
        "overloaded_systems": [str(row["power_system_code"]) for row in overloaded],
        "without_reading_count": len(missing),
        "total_capacity_watts": sum(int(row["capacity_watts"]) for row in rows),
        "total_load_watts": sum(
            int(row["load_watts"]) for row in rows if row["load_watts"] is not None
        ),
        "records": rows[offset : offset + limit],
        "total": len(rows),
    }
