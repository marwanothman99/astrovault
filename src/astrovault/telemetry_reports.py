"""Telemetry read side: latest, aggregates, and staleness.

Aggregates are one set-based query per channel; the mean is the exact
integer sum over count, rounded half-even to milli-units — never a
float average. A channel is stale when its latest reading is older
than three sampling periods (or it has never reported).
"""

from __future__ import annotations

from astrovault.registry_list import page_bounds
from astrovault.store import Row, Store
from astrovault.telemetry import enrich_reading
from astrovault.validation_dates import format_datetime, parse_datetime, parse_range, utc_now
from astrovault.validation_numbers import format_milli, round_half_even_div
from astrovault.validation_text import optional_code, require_code
from astrovault.vocab_engineering import TELEMETRY_QUALITIES


def latest_readings(store: Store, channel_code: str | None = None) -> tuple[list[Row], int]:
    """Latest reading per channel (one channel when named), set-based."""
    channel = optional_code(channel_code, "channel_code")
    if channel is not None:
        store.fetch("telemetry_channels", channel, "telemetry_channel")
    rows = store.query(
        "SELECT r.* FROM telemetry_readings r "
        "JOIN (SELECT channel_code, MAX(recorded_at) AS latest FROM telemetry_readings "
        "GROUP BY channel_code) m "
        "ON m.channel_code = r.channel_code AND m.latest = r.recorded_at "
        "WHERE (:channel IS NULL OR r.channel_code = :channel) "
        "ORDER BY r.channel_code",
        {"channel": channel},
    )
    return [enrich_reading(row) for row in rows], len(rows)


def aggregate_readings(
    store: Store,
    *,
    channel_code: str,
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict[str, object]:
    """Count/min/max/mean and breach/quality counts for one channel.

    The mean is ``round_half_even(sum_milli / count)`` in milli-units,
    computed from the exact integer sum — never a float average.
    """
    channel_code = require_code(channel_code, "channel_code")
    channel = store.fetch("telemetry_channels", channel_code, "telemetry_channel")
    window = parse_range(from_date, to_date)
    row = store.query_one(
        "SELECT COUNT(*) AS n, COALESCE(SUM(value_milli), 0) AS total_milli, "
        "MIN(value_milli) AS min_milli, MAX(value_milli) AS max_milli, "
        "SUM(breach_level = 'warn') AS warn_breaches, "
        "SUM(breach_level = 'crit') AS crit_breaches, "
        "SUM(quality = 'good') AS good, SUM(quality = 'suspect') AS suspect, "
        "SUM(quality = 'bad') AS bad "
        "FROM telemetry_readings WHERE channel_code = :channel "
        "AND (:from_ts IS NULL OR recorded_at >= :from_ts) "
        "AND (:to_ts IS NULL OR recorded_at < :to_ts)",
        {"channel": channel_code, **window.params()},
    )
    assert row is not None  # noqa: S101 - aggregate always returns one row
    count = int(row["n"])
    mean_milli = round_half_even_div(int(row["total_milli"]), count) if count else None
    return {
        "channel_code": channel_code,
        "unit": channel["unit"],
        "filters": window.filters(),
        "count": count,
        "sum_milli": int(row["total_milli"]),
        "min_milli": row["min_milli"],
        "max_milli": row["max_milli"],
        "min_value": format_milli(int(row["min_milli"])) if count else None,
        "max_value": format_milli(int(row["max_milli"])) if count else None,
        "mean_milli": mean_milli,
        "mean_value": format_milli(mean_milli) if mean_milli is not None else None,
        "warn_breaches": int(row["warn_breaches"] or 0),
        "crit_breaches": int(row["crit_breaches"] or 0),
        "quality_counts": {quality: int(row[quality] or 0) for quality in TELEMETRY_QUALITIES},
    }


def stale_channels(
    store: Store, *, as_of: str | None = None, limit: int = 100, offset: int = 0
) -> dict[str, object]:
    """Active channels with no reading within three sampling periods.

    A channel that has never reported is stale. ``as_of`` defaults to
    now (UTC); ages are whole seconds from the latest reading.
    """
    moment = parse_datetime(as_of, "as_of") if as_of else utc_now()
    stamp = format_datetime(moment)
    limit, offset = page_bounds(limit, offset)
    count = store.query_one(
        """
        SELECT COUNT(*) AS n FROM (
          SELECT c.code FROM telemetry_channels c
          LEFT JOIN telemetry_readings r ON r.channel_code = c.code
          WHERE c.status = 'active' GROUP BY c.code
          HAVING MAX(r.recorded_at) IS NULL OR MAX(r.recorded_at) <
            strftime('%Y-%m-%dT%H:%M:%SZ', :as_of,
                     '-' || (c.sampling_seconds * 3) || ' seconds'))
        """,
        {"as_of": stamp},
    )
    total = int(count["n"]) if count else 0
    rows = store.query(
        """
        SELECT c.code AS channel_code, c.scope_type, c.scope_code, c.unit,
          c.sampling_seconds, c.sampling_seconds * 3 AS stale_after_seconds,
          MAX(r.recorded_at) AS last_recorded_at,
          CAST((julianday(:as_of) - julianday(MAX(r.recorded_at))) * 86400
               + 0.5 AS INTEGER) AS age_seconds
        FROM telemetry_channels c
        LEFT JOIN telemetry_readings r ON r.channel_code = c.code
        WHERE c.status = 'active' GROUP BY c.code
        HAVING MAX(r.recorded_at) IS NULL OR MAX(r.recorded_at) <
          strftime('%Y-%m-%dT%H:%M:%SZ', :as_of,
                   '-' || (c.sampling_seconds * 3) || ' seconds')
        ORDER BY c.code LIMIT :limit OFFSET :offset
        """,
        {"as_of": stamp, "limit": limit, "offset": offset},
    )
    return {"as_of": stamp, "stale_count": total, "channels": rows}
