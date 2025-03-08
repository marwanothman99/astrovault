"""Per-site safety thresholds and condition evaluation.

Thresholds live in ``site_conditions``; a site with no configured row
evaluates against the defaults below. Evaluation is exact integer
comparison in tenths/percents: at the limit is safe, one unit over is a
breach. See :mod:`astrovault.conditions` for readings and the
safe/unsafe/unknown contract.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault.conditions import enrich_reading
from astrovault.errors import conflict, refuse
from astrovault.store import Row, Store
from astrovault.validation_dates import (
    format_datetime,
    parse_datetime,
    utc_now,
)
from astrovault.validation_numbers import (
    format_tenths,
    parse_decimal_tenths,
    require_int,
)
from astrovault.validation_text import (
    require_actor_code,
    require_code,
    require_text,
)

DEFAULT_MAX_WIND_TENTHS = 150  # 15.0 m/s
DEFAULT_MAX_HUMIDITY_PERCENT = 85
DEFAULT_MIN_TEMPERATURE_TENTHS = -100  # -10.0 C
DEFAULT_MAX_TEMPERATURE_TENTHS = 300  # 30.0 C
DEFAULT_MAX_READING_AGE_MINUTES = 180


def _thresholds_row(store: Store, site_code: str) -> Row:
    store.fetch("sites", site_code, "site")
    configured = store.query_one("SELECT * FROM site_conditions WHERE site_code = ?", (site_code,))
    if configured is not None:
        configured["configured"] = True
        return configured
    return {
        "site_code": site_code,
        "max_wind_tenths": DEFAULT_MAX_WIND_TENTHS,
        "max_humidity_percent": DEFAULT_MAX_HUMIDITY_PERCENT,
        "min_temperature_tenths": DEFAULT_MIN_TEMPERATURE_TENTHS,
        "max_temperature_tenths": DEFAULT_MAX_TEMPERATURE_TENTHS,
        "max_reading_age_minutes": DEFAULT_MAX_READING_AGE_MINUTES,
        "configured": False,
    }


def _enrich_thresholds(row: Row) -> Row:
    row["max_wind_ms"] = format_tenths(int(row["max_wind_tenths"]))
    row["min_temperature_c"] = format_tenths(int(row["min_temperature_tenths"]))
    row["max_temperature_c"] = format_tenths(int(row["max_temperature_tenths"]))
    return row


def get_site_thresholds(store: Store, site_code: str) -> Row:
    return _enrich_thresholds(_thresholds_row(store, require_code(site_code, "site_code")))


def set_site_thresholds(
    store: Store,
    *,
    actor: str,
    site_code: str,
    max_wind_ms: str | int,
    max_humidity_percent: int,
    min_temperature_c: str | int,
    max_temperature_c: str | int,
    max_reading_age_minutes: int = DEFAULT_MAX_READING_AGE_MINUTES,
) -> Row:
    actor, site_code = require_actor_code(actor, site_code, "site_code")
    values = {
        "max_wind_tenths": require_int(
            parse_decimal_tenths(max_wind_ms, "max_wind_ms"),
            "max_wind_tenths",
            minimum=1,
            maximum=750,
        ),
        "max_humidity_percent": require_int(
            max_humidity_percent, "max_humidity_percent", minimum=1, maximum=100
        ),
        "min_temperature_tenths": require_int(
            parse_decimal_tenths(min_temperature_c, "min_temperature_c"),
            "min_temperature_tenths",
            minimum=-800,
            maximum=600,
        ),
        "max_temperature_tenths": require_int(
            parse_decimal_tenths(max_temperature_c, "max_temperature_c"),
            "max_temperature_tenths",
            minimum=-800,
            maximum=600,
        ),
        "max_reading_age_minutes": require_int(
            max_reading_age_minutes, "max_reading_age_minutes", minimum=1, maximum=10080
        ),
    }
    if values["min_temperature_tenths"] >= values["max_temperature_tenths"]:
        raise refuse("invalid_threshold_range", "min_temperature_c must be below max_temperature_c")
    with store.transaction():
        store.fetch("sites", site_code, "site")
        stamp = rc.now_text()
        store.conn.execute(
            "INSERT INTO site_conditions(site_code, max_wind_tenths, "
            "max_humidity_percent, min_temperature_tenths, max_temperature_tenths, "
            "max_reading_age_minutes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(site_code) DO UPDATE SET "
            "max_wind_tenths = excluded.max_wind_tenths, "
            "max_humidity_percent = excluded.max_humidity_percent, "
            "min_temperature_tenths = excluded.min_temperature_tenths, "
            "max_temperature_tenths = excluded.max_temperature_tenths, "
            "max_reading_age_minutes = excluded.max_reading_age_minutes, "
            "updated_at = excluded.updated_at",
            (site_code, *values.values(), stamp, stamp),
        )
        store.audit(actor, "conditions.set_thresholds", "site_conditions", site_code, values)
        return get_site_thresholds(store, site_code)


def _breaches(reading: Row, thresholds: Row) -> list[dict[str, str]]:
    checks = (
        (
            "wind_speed_ms",
            int(reading["wind_speed_tenths"]) > int(thresholds["max_wind_tenths"]),
            format_tenths(int(thresholds["max_wind_tenths"])),
            format_tenths(int(reading["wind_speed_tenths"])),
        ),
        (
            "humidity_percent",
            int(reading["humidity_percent"]) > int(thresholds["max_humidity_percent"]),
            str(thresholds["max_humidity_percent"]),
            str(reading["humidity_percent"]),
        ),
        (
            "min_temperature_c",
            int(reading["temperature_tenths"]) < int(thresholds["min_temperature_tenths"]),
            format_tenths(int(thresholds["min_temperature_tenths"])),
            format_tenths(int(reading["temperature_tenths"])),
        ),
        (
            "max_temperature_c",
            int(reading["temperature_tenths"]) > int(thresholds["max_temperature_tenths"]),
            format_tenths(int(thresholds["max_temperature_tenths"])),
            format_tenths(int(reading["temperature_tenths"])),
        ),
    )
    return [
        {"threshold": name, "limit": limit, "observed": observed}
        for name, breached, limit, observed in checks
        if breached
    ]


def evaluate_conditions(
    store: Store, site_code: str, *, at: str | None = None
) -> dict[str, object]:
    """Safe/unsafe/unknown for one site at one moment (default: now)."""
    site_code = require_code(site_code, "site_code")
    moment = parse_datetime(at, "at") if at else utc_now()
    thresholds = get_site_thresholds(store, site_code)
    reading = store.query_one(
        "SELECT * FROM environmental_readings WHERE site_code = ? AND recorded_at <= ? "
        "ORDER BY recorded_at DESC, id DESC LIMIT 1",
        (site_code, format_datetime(moment)),
    )
    result: dict[str, object] = {
        "site_code": site_code,
        "evaluated_at": format_datetime(moment),
        "thresholds": thresholds,
        "max_reading_age_minutes": thresholds["max_reading_age_minutes"],
        "reading": enrich_reading(reading) if reading is not None else None,
        "age_minutes": None,
        "breaches": [],
    }
    if reading is None:
        result.update(status="unknown", safe=False, reason="no_reading")
        return result
    recorded = parse_datetime(str(reading["recorded_at"]), "recorded_at")
    age_minutes = int((moment - recorded).total_seconds()) // 60
    result["age_minutes"] = age_minutes
    if age_minutes > int(thresholds["max_reading_age_minutes"]):
        result.update(status="unknown", safe=False, reason="stale_reading")
        return result
    breaches = _breaches(reading, thresholds)
    result["breaches"] = breaches
    result.update(
        status="unsafe" if breaches else "safe",
        safe=not breaches,
        reason="threshold_breach" if breaches else "within_thresholds",
    )
    return result


def ensure_conditions_allow_start(
    store: Store, site_code: str, *, override_reason: str | None = None
) -> dict[str, object]:
    """Gate a run start on conditions; returns the evaluation for the audit.

    A fresh threshold breach refuses the start unless ``override_reason``
    is given (the caller records it, with the actor, in the audit).
    Unknown conditions — no reading or a stale one — warn, never block.
    """
    override = (
        require_text(override_reason, "override_conditions")
        if override_reason is not None
        else None
    )
    evaluation = evaluate_conditions(store, site_code)
    if evaluation["status"] == "unsafe" and override is None:
        breaches = evaluation["breaches"]
        assert isinstance(breaches, list)  # noqa: S101 - built above
        named = ", ".join(
            f"{breach['threshold']} {breach['observed']} over limit {breach['limit']}"
            for breach in breaches
        )
        raise conflict(
            "conditions_unsafe",
            f"conditions at {site_code} are unsafe ({named}); "
            "pass --override-conditions with a reason to start anyway",
        )
    evaluation["override_reason"] = override
    return evaluation
