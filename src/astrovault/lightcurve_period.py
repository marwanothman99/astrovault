"""Period search and phase folding for photometric light curves.

The search is the shared ``periodogram`` module radial velocities
use; this module states only what is photometry-specific: the
series source (``good`` points in one filter, ``suspect`` only
on request), the declared grid caps shared with the RV search,
and milli-magnitude payload words. Brighter is smaller, so a
phase of maximum is the faintest phase of the fitted sinusoid;
the payload says so rather than flipping signs to hide it.
"""

from __future__ import annotations

from datetime import datetime

from astrovault import validation_numbers as vn
from astrovault import vocab_exoplanets as vx
from astrovault import vocab_photometry as vp
from astrovault.errors import refuse, state
from astrovault.periodogram import lomb_scargle, phase_bins
from astrovault.photometry_points import series_points
from astrovault.store import Row, Store
from astrovault.validation_dates import parse_datetime


def period_bound(text: str | int | None, micro: int | None, field: str) -> int:
    """One period bound as exact micro-days within declared limits."""
    return vn.parse_exact_bounded(
        text,
        micro,
        vn.parse_decimal_micro,
        field,
        minimum=vx.MIN_PERIOD_MICRO_DAYS,
        maximum=vx.MAX_PERIOD_MICRO_DAYS,
    )


def series_arrays(rows: list[Row]) -> tuple[list[datetime], list[float], list[float]]:
    """Moments, magnitudes, and sigmas for one stored series."""
    moments = [parse_datetime(str(row["observed_at"]), "observed_at") for row in rows]
    values = [float(row["magnitude_milli"]) for row in rows]
    sigmas = [float(row["uncertainty_milli"]) for row in rows]
    return moments, values, sigmas


def period_search(
    store: Store,
    *,
    target_code: str,
    filter_name: str,
    instrument_code: str | None = None,
    include_suspect: bool = False,
    min_period_days: str | int | None = None,
    min_period_micro_days: int | None = None,
    max_period_days: str | int | None = None,
    max_period_micro_days: int | None = None,
    oversample: int = vx.DEFAULT_OVERSAMPLE,
    top: int = vx.DEFAULT_TOP_PEAKS,
) -> dict[str, object]:
    """Top Lomb-Scargle peaks for a target's light curve in one filter."""
    rows = series_points(
        store,
        target_code,
        filter_name,
        instrument_code=instrument_code,
        include_suspect=include_suspect,
    )
    count = len(rows)
    if count < vp.MIN_PERIOD_SEARCH_POINTS:
        raise state(
            "insufficient_observations",
            f"period search needs at least {vp.MIN_PERIOD_SEARCH_POINTS} "
            f"points; target {target_code} has {count} in filter {filter_name}",
        )
    min_period = period_bound(min_period_days, min_period_micro_days, "min_period_days")
    max_period = period_bound(max_period_days, max_period_micro_days, "max_period_days")
    if min_period >= max_period:
        raise refuse(
            "invalid_period_range",
            f"min_period_days {vn.format_micro(min_period)} must be below "
            f"max_period_days {vn.format_micro(max_period)}",
        )
    oversample = vn.require_int(oversample, "oversample", minimum=1, maximum=vx.MAX_OVERSAMPLE)
    top = vn.require_int(top, "top", minimum=1, maximum=vx.MAX_TOP_PEAKS)
    moments, values, sigmas = series_arrays(rows)
    origin = moments[0]
    times = [(moment - origin).total_seconds() / 86_400.0 for moment in moments]
    if times[-1] - times[0] <= 0:
        raise state(
            "insufficient_baseline", "all points share one instant; no period is measurable"
        )
    result = lomb_scargle(
        times,
        values,
        sigmas,
        min_period_micro_days=min_period,
        max_period_micro_days=max_period,
        oversample=oversample,
        top=top,
        max_frequencies=vx.MAX_PERIODOGRAM_FREQUENCIES,
        max_work=vx.MAX_PERIODOGRAM_WORK,
        noun="points",
    )
    peaks: list[Row] = [
        {
            "rank": rank,
            "period_micro_days": peak.period_micro_days,
            "period_days": vn.format_micro(peak.period_micro_days),
            "frequency_micro_cycles_per_day": peak.frequency_micro_cycles_per_day,
            "power_milli": peak.power_milli,
            "power": vn.format_milli(peak.power_milli),
            "semi_amplitude_milli": peak.semi_amplitude_milli,
            "semi_amplitude": vn.format_milli(peak.semi_amplitude_milli),
            "phase_of_maximum_milli": peak.phase_of_maximum_milli,
            "false_alarm_ppm": peak.false_alarm_ppm,
            "log10_false_alarm_milli": peak.log10_false_alarm_milli,
        }
        for rank, peak in enumerate(result.peaks, start=1)
    ]
    return {
        "target_code": target_code,
        "filter_name": filter_name,
        "instrument_code": instrument_code,
        "observation_count": count,
        "baseline_milli_days": round(result.baseline_days * 1000),
        "min_period_days": vn.format_micro(min_period),
        "max_period_days": vn.format_micro(max_period),
        "oversample": oversample,
        "frequency_count": result.frequency_count,
        "independent_frequencies_milli": round(result.independent_frequencies * 1000),
        "method": "generalised Lomb-Scargle (floating mean, inverse-variance weights)",
        "false_alarm_note": (
            "approximation over roughly independent frequencies; aliases and "
            "correlated noise move the true rate"
        ),
        "magnitude_note": "brighter is smaller; phase of maximum is the faintest phase",
        "records": peaks,
        "total": len(peaks),
    }


def phase_fold(
    store: Store,
    *,
    target_code: str,
    filter_name: str,
    instrument_code: str | None = None,
    include_suspect: bool = False,
    period_days: str | int | None = None,
    period_micro_days: int | None = None,
    epoch_at: str | None = None,
    bins: int = vx.DEFAULT_PHASE_BINS,
) -> dict[str, object]:
    """Exact binned phase fold of a light curve at one period."""
    rows = series_points(
        store,
        target_code,
        filter_name,
        instrument_code=instrument_code,
        include_suspect=include_suspect,
    )
    if not rows:
        raise state(
            "insufficient_observations",
            f"target {target_code} has no {filter_name} photometry points",
        )
    period = period_bound(period_days, period_micro_days, "period_days")
    bins = vn.require_int(bins, "bins", minimum=vx.MIN_PHASE_BINS, maximum=vx.MAX_PHASE_BINS)
    moments, _values, _sigmas = series_arrays(rows)
    epoch = parse_datetime(epoch_at, "epoch_at") if epoch_at else moments[0]
    folded = phase_bins(
        moments,
        [int(row["magnitude_milli"]) for row in rows],
        [int(row["uncertainty_milli"]) for row in rows],
        period_micro_days=period,
        epoch=epoch,
        bins=bins,
    )
    records: list[Row] = [
        {
            "bin": record["bin"],
            "phase_start_milli": record["phase_start_milli"],
            "phase_end_milli": record["phase_end_milli"],
            "count": record["count"],
            "mean_milli": record["mean_milli"],
            "mean": (
                vn.format_milli(int(record["mean_milli"]))  # type: ignore[arg-type]
                if record["mean_milli"] is not None
                else None
            ),
            "weighted_mean_milli": record["weighted_mean_milli"],
            "min_milli": record["min_milli"],
            "max_milli": record["max_milli"],
        }
        for record in folded
    ]
    return {
        "target_code": target_code,
        "filter_name": filter_name,
        "instrument_code": instrument_code,
        "period_micro_days": period,
        "period_days": vn.format_micro(period),
        "epoch_at": epoch.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "bins": bins,
        "observation_count": len(rows),
        "records": records,
        "total": bins,
    }
