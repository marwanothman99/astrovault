"""Nightly image-quality summary: order statistics and correlation.

A night is noon-to-noon UTC labelled by its evening date, so readings
either side of midnight belong to one observing night. Percentiles
are exact nearest-rank order statistics: the p-th percentile of n
sorted values is the value at rank ``ceil(p/100 * n)`` (1-indexed),
so the median of an even count is the lower of the two middle values
— a measured value, never an interpolated fiction. Fractions of the
night below seeing thresholds are floored basis points of the reading
count (each reading is one sample; the summary does not invent a
time weighting the sampling may not support).

The seeing/wind correlation pairs image-quality readings with
environmental readings at the same site and instant inside the night.
Pearson sums are exact integers; only the final square root is
floating point, reported as milli-units, beside the exact squared
correlation in basis points. Fewer than two pairs, or zero variance
on either side, reports no correlation rather than a spurious one.

The per-night trend report is the season-scale companion: every
noon-to-noon night with readings in a range contributes its count
and nearest-rank median, p10, and p90 seeing, and the headline is
the median of the nightly medians. That second-level median keeps
one densely sampled night from dominating a season the way pooling
every sample would, and it is again a measured nightly value rather
than an average of averages. Both reports are partial answers
(exit 1) while they hold no readings, and the single-night summary
also exits 1 while its median exceeds a declared ceiling, so a
night-quality cron can alert without parsing the payload. Scoping
either report to one telescope keeps dome seeing from being
averaged into the site's free-atmosphere record. Thresholds are
validated as seeing values themselves, so a fraction-below figure
is never computed against a bound no reading could cross.
"""

from __future__ import annotations

import math
from datetime import date, timedelta

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_optics as vo
from astrovault.errors import refuse
from astrovault.registry_list import page_bounds
from astrovault.store import Row, Store
from astrovault.validation_dates import parse_date, parse_datetime, parse_range


def percentile_nearest_rank(sorted_values: list[int], percent: int) -> int:
    """Nearest-rank percentile of pre-sorted values; percent in 1..100."""
    if not sorted_values:
        raise refuse("percentile_of_empty", "a percentile needs at least one value")
    rank = -(-percent * len(sorted_values) // 100)
    return sorted_values[max(1, rank) - 1]


def night_window(night: date) -> tuple[str, str]:
    """Noon-to-noon UTC window for a night, [from, to) as stored text."""
    start = f"{night.isoformat()}T12:00:00Z"
    end = f"{(night + timedelta(days=1)).isoformat()}T12:00:00Z"
    return start, end


def night_of(recorded_at: str) -> date:
    """The evening date of the noon-to-noon night containing an instant."""
    return (parse_datetime(recorded_at, "recorded_at") - timedelta(hours=12)).date()


def _median(values: list[int]) -> int | None:
    return percentile_nearest_rank(sorted(values), 50) if values else None


def _correlation(pairs: list[tuple[int, int]]) -> dict[str, object]:
    """Pearson seeing/wind correlation from exact integer sums."""
    result: dict[str, object] = {
        "pairs": len(pairs),
        "correlation_milli": None,
        "correlation": None,
        "correlation_squared_bps": None,
        "mean_wind_speed_tenths": None,
        "mean_seeing_milli_arcsec": None,
    }
    if len(pairs) < 2:
        return result
    n = len(pairs)
    sum_x = sum(wind for wind, _seeing in pairs)
    sum_y = sum(seeing for _wind, seeing in pairs)
    sum_xx = sum(wind * wind for wind, _seeing in pairs)
    sum_yy = sum(seeing * seeing for _wind, seeing in pairs)
    sum_xy = sum(wind * seeing for wind, seeing in pairs)
    numerator = n * sum_xy - sum_x * sum_y
    variance_x = n * sum_xx - sum_x * sum_x
    variance_y = n * sum_yy - sum_y * sum_y
    result["mean_wind_speed_tenths"] = vn.round_half_even_div(sum_x, n)
    result["mean_seeing_milli_arcsec"] = vn.round_half_even_div(sum_y, n)
    if variance_x <= 0 or variance_y <= 0:
        return result
    milli = round(1000 * numerator / math.sqrt(variance_x * variance_y))
    result["correlation_milli"] = milli
    result["correlation"] = vn.format_milli(milli)
    result["correlation_squared_bps"] = vn.round_half_even_div(
        numerator * numerator * 10_000, variance_x * variance_y
    )
    return result


def _thresholds(values: tuple[int, ...]) -> tuple[int, ...]:
    checked = {
        vn.require_int(value, "threshold_milli_arcsec", minimum=1, maximum=10_000)
        for value in values
    }
    if not checked:
        raise refuse("thresholds_required", "give at least one seeing threshold")
    return tuple(sorted(checked))


def nightly_iq_summary(
    store: Store,
    *,
    site_code: str,
    night: str | None = None,
    telescope_code: str | None = None,
    thresholds_milli: tuple[int, ...] = vo.IQ_DEFAULT_SEEING_THRESHOLDS_MILLI,
    max_median_seeing_milli: int | None = None,
) -> dict[str, object]:
    """One night's image quality at a site; partial while empty/over.

    ``ok`` is false when the night has no readings, or when a declared
    median-seeing ceiling is exceeded, so the CLI exits 1 with the
    full summary printed either way.
    """
    site_code = vt.require_code(site_code, "site_code")
    telescope_code = vt.optional_code(telescope_code, "telescope_code")
    thresholds = _thresholds(thresholds_milli)
    ceiling = vn.optional_int(
        max_median_seeing_milli, "max_median_seeing_milli", minimum=1, maximum=10_000
    )
    store.fetch("sites", site_code, "site")
    if telescope_code is not None:
        store.fetch("telescopes", telescope_code, "telescope")
    if night is not None:
        night_date: date | None = parse_date(night, "night")
    else:
        latest = store.query_one(
            "SELECT MAX(recorded_at) AS latest FROM image_quality_readings "
            "WHERE site_code = ? AND (? IS NULL OR telescope_code = ?)",
            (site_code, telescope_code, telescope_code),
        )
        night_date = (
            night_of(str(latest["latest"])) if latest and latest["latest"] is not None else None
        )
    rows: list[Row] = []
    pairs: list[tuple[int, int]] = []
    if night_date is not None:
        start, end = night_window(night_date)
        rows = store.query(
            "SELECT * FROM image_quality_readings WHERE site_code = ? "
            "AND (? IS NULL OR telescope_code = ?) "
            "AND recorded_at >= ? AND recorded_at < ? "
            "ORDER BY recorded_at, id",
            (site_code, telescope_code, telescope_code, start, end),
        )
        pair_rows = store.query(
            "SELECT e.wind_speed_tenths AS wind, q.seeing_milli_arcsec AS seeing "
            "FROM image_quality_readings q "
            "JOIN environmental_readings e ON e.site_code = q.site_code "
            "AND e.recorded_at = q.recorded_at "
            "WHERE q.site_code = ? AND (? IS NULL OR q.telescope_code = ?) "
            "AND q.recorded_at >= ? AND q.recorded_at < ? "
            "ORDER BY q.recorded_at, q.id",
            (site_code, telescope_code, telescope_code, start, end),
        )
        pairs = [(int(row["wind"]), int(row["seeing"])) for row in pair_rows]
    seeing = sorted(int(row["seeing_milli_arcsec"]) for row in rows)
    median = _median(seeing)
    by_source: dict[str, int] = {}
    for row in rows:
        by_source[str(row["source"])] = by_source.get(str(row["source"]), 0) + 1
    return {
        "ok": bool(rows) and (ceiling is None or (median is not None and median <= ceiling)),
        "site_code": site_code,
        "telescope_code": telescope_code,
        "night": night_date.isoformat() if night_date else None,
        "readings": len(rows),
        "by_source": by_source,
        "seeing_milli_arcsec": {
            "median": median,
            "p10": percentile_nearest_rank(seeing, 10) if seeing else None,
            "p90": percentile_nearest_rank(seeing, 90) if seeing else None,
            "min": seeing[0] if seeing else None,
            "max": seeing[-1] if seeing else None,
            "mean": vn.round_half_even_div(sum(seeing), len(seeing)) if seeing else None,
        },
        "median_seeing_arcsec": vn.format_milli(median) if median is not None else None,
        "ellipticity_milli_median": _median(
            [int(row["ellipticity_milli"]) for row in rows if row["ellipticity_milli"] is not None]
        ),
        "sky_brightness_milli_mag_median": _median(
            [
                int(row["sky_brightness_milli_mag_per_arcsec2"])
                for row in rows
                if row["sky_brightness_milli_mag_per_arcsec2"] is not None
            ]
        ),
        "extinction_milli_mag_median": _median(
            [
                int(row["extinction_milli_mag_per_airmass"])
                for row in rows
                if row["extinction_milli_mag_per_airmass"] is not None
            ]
        ),
        "below_thresholds": [
            {
                "threshold_milli_arcsec": threshold,
                "readings_below": sum(1 for value in seeing if value < threshold),
                "fraction_bps": vn.share_bps(
                    sum(1 for value in seeing if value < threshold), len(seeing)
                ),
            }
            for threshold in thresholds
        ],
        "seeing_wind_correlation": _correlation(pairs),
        "max_median_seeing_milli": ceiling,
    }


def latest_night_seeing(store: Store) -> dict[str, object]:
    """Median seeing of the most recent night with readings (metrics)."""
    latest = store.query_one("SELECT MAX(recorded_at) AS latest FROM image_quality_readings")
    if latest is None or latest["latest"] is None:
        return {"last_night": None, "median_seeing_milli_arcsec": None, "readings": 0}
    night = night_of(str(latest["latest"]))
    start, end = night_window(night)
    rows = store.query(
        "SELECT seeing_milli_arcsec FROM image_quality_readings "
        "WHERE recorded_at >= ? AND recorded_at < ?",
        (start, end),
    )
    seeing = sorted(int(row["seeing_milli_arcsec"]) for row in rows)
    return {
        "last_night": night.isoformat(),
        "median_seeing_milli_arcsec": _median(seeing),
        "readings": len(seeing),
    }


def iq_nights_report(
    store: Store,
    *,
    site_code: str,
    from_date: str | None = None,
    to_date: str | None = None,
    telescope_code: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, object]:
    """Per-night seeing medians over a range, oldest night first.

    The trend companion to the single-night summary: each noon-to-noon
    night with readings reports its count and nearest-rank median,
    p10, and p90 seeing, plus the median of the nightly medians, so a
    season's image quality can be judged without re-reading every
    sample. Partial (exit 1) while the range holds no readings.
    """
    site_code = vt.require_code(site_code, "site_code")
    telescope_code = vt.optional_code(telescope_code, "telescope_code")
    window = parse_range(from_date, to_date)
    store.fetch("sites", site_code, "site")
    if telescope_code is not None:
        store.fetch("telescopes", telescope_code, "telescope")
    start = f"{window.from_date.isoformat()}T12:00:00Z" if window.from_date else None
    end = (
        f"{(window.to_date + timedelta(days=1)).isoformat()}T12:00:00Z" if window.to_date else None
    )
    rows = store.query(
        "SELECT recorded_at, seeing_milli_arcsec FROM image_quality_readings "
        "WHERE site_code = ? AND (? IS NULL OR telescope_code = ?) "
        "AND (? IS NULL OR recorded_at >= ?) AND (? IS NULL OR recorded_at < ?) "
        "ORDER BY recorded_at, id",
        (site_code, telescope_code, telescope_code, start, start, end, end),
    )
    by_night: dict[date, list[int]] = {}
    for row in rows:
        by_night.setdefault(night_of(str(row["recorded_at"])), []).append(
            int(row["seeing_milli_arcsec"])
        )
    records: list[dict[str, object]] = []
    for night in sorted(by_night):
        seeing = sorted(by_night[night])
        records.append(
            {
                "night": night.isoformat(),
                "readings": len(seeing),
                "median_seeing_milli_arcsec": percentile_nearest_rank(seeing, 50),
                "p10_seeing_milli_arcsec": percentile_nearest_rank(seeing, 10),
                "p90_seeing_milli_arcsec": percentile_nearest_rank(seeing, 90),
                "min_seeing_milli_arcsec": seeing[0],
                "max_seeing_milli_arcsec": seeing[-1],
            }
        )
    medians = [percentile_nearest_rank(sorted(values), 50) for values in by_night.values()]
    limit, offset = page_bounds(limit, offset)
    return {
        "ok": bool(records),
        "site_code": site_code,
        "telescope_code": telescope_code,
        **window.filters(),
        "nights": len(records),
        "readings": len(rows),
        "median_of_nightly_medians_milli_arcsec": _median(medians),
        "records": records[offset : offset + limit],
        "total": len(records),
    }
