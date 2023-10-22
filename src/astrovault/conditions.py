"""Environmental readings and per-site safety thresholds.

Quantities are exact integers: temperature, wind speed, and pressure in
tenths (decimal text in, fractions of a tenth refused), seeing in
thousandths, humidity and cloud cover whole percents. Threshold
evaluation is therefore exact — a reading exactly at a limit is safe,
one tenth over is a breach, with no float epsilon anywhere.

Evaluation has three answers: ``safe``, ``unsafe`` (a fresh reading
breaches a threshold), and ``unknown`` (no reading, or the latest is
older than the site's freshness limit). Run starts are refused on
``unsafe`` unless the operator overrides with a recorded reason;
``unknown`` warns but does not block, because a dead weather station
must not silently ground a network — the warning is audited instead.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.errors import ConflictError
from astrovault.store import Row, Store


def enrich_reading(row: Row) -> Row:
    if row.get("id") is not None:
        row["temperature_c"] = v.format_tenths(int(row["temperature_tenths"]))
        row["wind_speed_ms"] = v.format_tenths(int(row["wind_speed_tenths"]))
        row["pressure_hpa"] = v.format_tenths(int(row["pressure_tenths"]))
        seeing = row["seeing_milli_arcsec"]
        row["seeing_arcsec"] = v.format_milli(int(seeing)) if seeing is not None else None
    return row


def record_reading(
    store: Store,
    *,
    actor: str,
    site_code: str,
    recorded_at: str,
    temperature_c: str | int,
    humidity_percent: int,
    wind_speed_ms: str | int,
    wind_direction_deg: int,
    pressure_hpa: str | int,
    seeing_arcsec: str | int | None = None,
    cloud_cover_percent: int | None = None,
) -> Row:
    actor = v.require_actor(actor)
    site_code = v.require_code(site_code, "site_code")
    recorded = v.require_minute_aligned(v.parse_datetime(recorded_at, "recorded_at"), "recorded_at")
    values: dict[str, object] = {
        "site_code": site_code,
        "recorded_at": v.format_datetime(recorded),
        "temperature_tenths": v.require_int(
            v.parse_decimal_tenths(temperature_c, "temperature_c"),
            "temperature_tenths",
            minimum=-800,
            maximum=600,
        ),
        "humidity_percent": v.require_int(
            humidity_percent, "humidity_percent", minimum=0, maximum=100
        ),
        "wind_speed_tenths": v.require_int(
            v.parse_decimal_tenths(wind_speed_ms, "wind_speed_ms"),
            "wind_speed_tenths",
            minimum=0,
            maximum=750,
        ),
        "wind_direction_deg": v.require_int(
            wind_direction_deg, "wind_direction_deg", minimum=0, maximum=359
        ),
        "pressure_tenths": v.require_int(
            v.parse_decimal_tenths(pressure_hpa, "pressure_hpa"),
            "pressure_tenths",
            minimum=4000,  # high-altitude sites sit far below sea-level pressure
            maximum=11000,
        ),
        "seeing_milli_arcsec": (
            v.require_int(
                v.parse_decimal_milli(seeing_arcsec, "seeing_arcsec"),
                "seeing_milli_arcsec",
                minimum=1,
                maximum=10000,
            )
            if seeing_arcsec is not None
            else None
        ),
        "cloud_cover_percent": (
            v.require_int(cloud_cover_percent, "cloud_cover_percent", minimum=0, maximum=100)
            if cloud_cover_percent is not None
            else None
        ),
    }
    with store.transaction():
        store.fetch("sites", site_code, "site")
        duplicate = store.query_one(
            "SELECT id FROM environmental_readings WHERE site_code = ? AND recorded_at = ?",
            (site_code, values["recorded_at"]),
        )
        if duplicate is not None:
            raise ConflictError(
                f"site {site_code} already has a reading at {values['recorded_at']}",
                code="environmental_reading_exists",
            )
        reading_id = rc.insert_row(store, "environmental_readings", values, stamp_updated=False)
        store.audit(
            actor,
            "conditions.record",
            "environmental_reading",
            str(reading_id),
            {"site": site_code, "recorded_at": values["recorded_at"]},
        )
        row = store.query_one("SELECT * FROM environmental_readings WHERE id = ?", (reading_id,))
        assert row is not None  # noqa: S101 - just inserted in this transaction
        return enrich_reading(row)


def list_readings(
    store: Store,
    *,
    site_code: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    rows, total = rc.paged_rows(
        store,
        select="*",
        from_sql="FROM environmental_readings",
        where="WHERE (:site IS NULL OR site_code = :site)",
        params={"site": v.optional_code(site_code, "site_code")},
        order_by="recorded_at DESC, id DESC",
        limit=limit,
        offset=offset,
    )
    return [enrich_reading(row) for row in rows], total


def latest_readings_per_site(store: Store) -> tuple[list[Row], int]:
    """Each site's newest reading (sites without one report nulls), set-based."""
    rows = store.query(
        "SELECT s.code AS site_code, s.name AS site_name, r.* FROM sites s "
        "LEFT JOIN (SELECT *, ROW_NUMBER() OVER (PARTITION BY site_code "
        "ORDER BY recorded_at DESC, id DESC) AS rank FROM environmental_readings) r "
        "ON r.site_code = s.code AND r.rank = 1 ORDER BY s.code"
    )
    # The join repeats site_code; the reading's own columns win when present.
    return [enrich_reading(row) for row in rows], len(rows)
