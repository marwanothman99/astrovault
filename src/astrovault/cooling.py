"""Cooling systems, readings, and deviation reporting.

A cooling system scopes to exactly one of a site (dome HVAC, chiller
plant) or an instrument (detector cryocooler). Setpoint, tolerance,
and readings are exact tenths of a degree Celsius; decimal text enters
(``--setpoint-c -110.5``) and fractions of a tenth are refused, never
rounded. Deviation is ``reading - setpoint`` in tenths; a reading is
out of band when its absolute deviation strictly exceeds the tolerance
(exactly at tolerance is in band).

Out-of-band minutes are an estimate from sampling intervals, stated
plainly: each out-of-band reading is assumed to persist until the next
reading of the same system inside the reported range, and the final
reading in range contributes zero because its persistence is unknown.
The estimate is computed set-based with a ``LEAD`` window; timestamps
are minute-aligned, so interval minutes are exact integers.
"""

from __future__ import annotations

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_facilities as vf
from astrovault.errors import refuse
from astrovault.facility_common import latest_child_sql, parse_at, record_reading, report_range
from astrovault.registry_common import page_bounds
from astrovault.registry_shapes import child_lister, entity_shapes, inserter
from astrovault.store import Row, Store
from astrovault.validation_dates import DateRange


def _tenths(value: str | int, field: str) -> int:
    return vn.require_int(
        vn.parse_decimal_tenths(value, field),
        field,
        minimum=vf.COOLING_MIN_TENTHS_C,
        maximum=vf.COOLING_MAX_TENTHS_C,
    )


def enrich_cooling(row: Row) -> Row:
    """Attach setpoint/tolerance as decimal text beside the tenths."""
    row["setpoint_c"] = vn.format_tenths(int(row["setpoint_tenths_c"]))
    row["tolerance_c"] = vn.format_tenths(int(row["tolerance_tenths_c"]))
    return row


_insert = inserter("cooling_systems", "cooling_system", enrich=enrich_cooling)


def create_cooling_system(
    store: Store,
    *,
    actor: str,
    code: str,
    kind: str,
    setpoint_c: str | int,
    site_code: str | None = None,
    instrument_code: str | None = None,
    tolerance_c: str | int | None = None,
    notes: str = "",
) -> Row:
    actor, code = vt.require_actor_code(actor, code)
    site_code, instrument_code = vt.optional_codes(
        site_code=site_code, instrument_code=instrument_code
    )
    if (site_code is None) == (instrument_code is None):
        raise refuse(
            "cooling_scope_required",
            "give exactly one of --site or --instrument for a cooling system",
        )
    kind = vt.require_choice(kind, vf.COOLING_KINDS, "kind")
    tolerance = (
        vn.require_int(
            vn.parse_decimal_tenths(tolerance_c, "tolerance_c"),
            "tolerance_tenths_c",
            minimum=0,
            maximum=vf.COOLING_MAX_TOLERANCE_TENTHS_C,
        )
        if tolerance_c is not None
        else vf.COOLING_DEFAULT_TOLERANCE_TENTHS_C
    )
    values: dict[str, object] = {
        "code": code,
        "site_code": site_code,
        "instrument_code": instrument_code,
        "kind": kind,
        "setpoint_tenths_c": _tenths(setpoint_c, "setpoint_c"),
        "tolerance_tenths_c": tolerance,
        "status": "operational",
        "notes": vt.optional_text(notes, "notes"),
    }
    with store.transaction():
        if site_code is not None:
            store.fetch("sites", site_code, "site")
        if instrument_code is not None:
            store.fetch("instruments", instrument_code, "instrument")
        return _insert(store, values, actor, kind=kind)


get_cooling_system, list_cooling_systems, set_cooling_system_status = entity_shapes(
    "cooling_systems",
    "cooling_system",
    vf.FACILITY_STATUSES,
    vf.FACILITY_TRANSITIONS,
    ("code", "kind"),
    enrich=enrich_cooling,
    filters=(
        ("site_code", None),
        ("instrument_code", None),
        ("kind", vf.COOLING_KINDS),
    ),
)


def record_cooling_reading(
    store: Store,
    *,
    actor: str,
    cooling_system_code: str,
    recorded_at: str,
    temperature_c: str | int,
    notes: str = "",
) -> Row:
    actor = vt.require_actor(actor)
    cooling_system_code = vt.require_code(cooling_system_code, "cooling_system_code")
    at = parse_at(recorded_at, "recorded_at")
    row = record_reading(
        store,
        actor=actor,
        table="cooling_readings",
        label="cooling_reading",
        parent_table="cooling_systems",
        parent_label="cooling_system",
        parent_column="cooling_system_code",
        parent_code=cooling_system_code,
        at_column="recorded_at",
        at=at,
        values={
            "temperature_tenths_c": _tenths(temperature_c, "temperature_c"),
            "notes": vt.optional_text(notes, "notes"),
        },
        audit_action="cooling.reading",
    )
    system = get_cooling_system(store, cooling_system_code)
    deviation = int(row["temperature_tenths_c"]) - int(system["setpoint_tenths_c"])
    row["temperature_c"] = vn.format_tenths(int(row["temperature_tenths_c"]))
    row["deviation_tenths_c"] = deviation
    row["out_of_band"] = abs(deviation) > int(system["tolerance_tenths_c"])
    return row


def _enrich_reading(row: Row) -> Row:
    row["temperature_c"] = vn.format_tenths(int(row["temperature_tenths_c"]))
    return row


list_cooling_readings = child_lister(
    "cooling_readings",
    "recorded_at DESC, id DESC",
    (("cooling_system_code", None),),
    parent=("cooling_system_code", "cooling_systems", "cooling_system"),
    enrich=_enrich_reading,
)


def cooling_latest_rows(store: Store, *, at: str | None) -> list[Row]:
    """Latest reading per cooling system with deviation arithmetic.

    Shared by the deviation report and facility readiness. Scope
    columns ride along so readiness can pick the systems covering a
    site (directly, or through a mounted instrument).
    """
    rows = store.query(
        "SELECT c.code AS cooling_system_code, c.site_code, c.instrument_code, "  # noqa: S608
        "c.kind, c.status, c.setpoint_tenths_c, c.tolerance_tenths_c, "
        "r.recorded_at, r.temperature_tenths_c FROM cooling_systems c "
        "LEFT JOIN ("
        + latest_child_sql("cooling_readings", "cooling_system_code", "recorded_at")
        + ") r "
        "ON r.cooling_system_code = c.code AND r.rank = 1 ORDER BY c.code",
        {"at": at},
    )
    for row in rows:
        temperature = row["temperature_tenths_c"]
        deviation = (
            int(temperature) - int(row["setpoint_tenths_c"]) if temperature is not None else None
        )
        row["deviation_tenths_c"] = deviation
        row["out_of_band"] = deviation is not None and abs(deviation) > int(
            row["tolerance_tenths_c"]
        )
    return rows


def _range_stats(store: Store, window: DateRange) -> dict[str, Row]:
    """Per-system reading/out-of-band aggregates over a date range."""
    params = window.params()
    rows = store.query(
        "SELECT cooling_system_code, COUNT(*) AS readings, "
        "SUM(out_of_band) AS out_of_band_readings, "
        "COALESCE(SUM(CASE WHEN out_of_band = 1 AND next_at IS NOT NULL "
        "THEN (CAST(strftime('%s', next_at) AS INTEGER) "
        "- CAST(strftime('%s', recorded_at) AS INTEGER)) / 60 "
        "ELSE 0 END), 0) AS out_of_band_minutes, "
        "SUM(deviation_tenths_c) AS deviation_sum, "
        "MAX(ABS(deviation_tenths_c)) AS max_abs_deviation_tenths_c FROM ("
        "SELECT r.cooling_system_code, r.recorded_at, "
        "r.temperature_tenths_c - c.setpoint_tenths_c AS deviation_tenths_c, "
        "CASE WHEN ABS(r.temperature_tenths_c - c.setpoint_tenths_c) "
        "> c.tolerance_tenths_c THEN 1 ELSE 0 END AS out_of_band, "
        "LEAD(r.recorded_at) OVER (PARTITION BY r.cooling_system_code "
        "ORDER BY r.recorded_at, r.id) AS next_at "
        "FROM cooling_readings r "
        "JOIN cooling_systems c ON c.code = r.cooling_system_code "
        "WHERE (:from_ts IS NULL OR r.recorded_at >= :from_ts) "
        "AND (:to_ts IS NULL OR r.recorded_at < :to_ts)) "
        "GROUP BY cooling_system_code",
        {"from_ts": params["from_ts"], "to_ts": params["to_ts"]},
    )
    return {str(row["cooling_system_code"]): row for row in rows}


def cooling_deviation_report(
    store: Store,
    *,
    cooling_system_code: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, object]:
    """Deviation per system; partial (exit 1) while any reading is out.

    ``ok`` judges the reported range: any out-of-band reading in range
    fails the report, with the sampling-interval minute estimate and
    the latest deviation stated per system.
    """
    cooling_system_code = vt.optional_code(cooling_system_code, "cooling_system_code")
    if cooling_system_code is not None:
        store.fetch("cooling_systems", cooling_system_code, "cooling_system")
    window = report_range(from_date, to_date)
    limit, offset = page_bounds(limit, offset)
    stats = _range_stats(store, window)
    rows = [
        row
        for row in cooling_latest_rows(store, at=None)
        if cooling_system_code is None or row["cooling_system_code"] == cooling_system_code
    ]
    for row in rows:
        stat = stats.get(str(row["cooling_system_code"]))
        readings = int(stat["readings"]) if stat else 0
        row["readings_in_range"] = readings
        row["out_of_band_readings"] = int(stat["out_of_band_readings"]) if stat else 0
        row["out_of_band_minutes_estimate"] = int(stat["out_of_band_minutes"]) if stat else 0
        row["mean_deviation_tenths_c"] = (
            vn.round_half_even_div(int(stat["deviation_sum"]), readings) if stat else None
        )
        row["max_abs_deviation_tenths_c"] = (
            int(stat["max_abs_deviation_tenths_c"]) if stat else None
        )
    out_of_band = sum(int(row["out_of_band_readings"]) for row in rows)
    return {
        "ok": out_of_band == 0,
        "cooling_system_code": cooling_system_code,
        **window.filters(),
        "systems": len(rows),
        "out_of_band_readings": out_of_band,
        "out_of_band_minutes_estimate": sum(
            int(row["out_of_band_minutes_estimate"]) for row in rows
        ),
        "records": rows[offset : offset + limit],
        "total": len(rows),
    }
