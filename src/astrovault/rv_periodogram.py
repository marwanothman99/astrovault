"""Lomb-Scargle periodogram and phase folding for RV series.

The search itself is the shared ``periodogram`` module (also used
by photometric light curves); this module states only what is
radial-velocity specific: the series source, the declared caps in
``vocab_exoplanets``, and the milli-m/s payload words. Phase of
maximum is relative to the first velocity in the series;
comparing phases between two series with different first
instants without converting through the period is a category
error the payload cannot prevent, only document. A period quoted
to the micro-day from the peak grid is a grid location, not a
measurement uncertainty, and the semi-amplitude assumes a
sinusoid, so an eccentric orbit's true excursion is larger.
"""

from __future__ import annotations

from datetime import datetime

from astrovault import validation_numbers as vn
from astrovault import vocab_exoplanets as vx
from astrovault.errors import refuse, state
from astrovault.periodogram import lomb_scargle, phase_bins
from astrovault.rv_observations import rv_series
from astrovault.store import Row, Store
from astrovault.validation_dates import parse_datetime


def _period_bound(text: str | int | None, micro: int | None, field: str) -> int:
    """One period bound as exact micro-days within declared limits."""
    return vn.parse_exact_bounded(
        text,
        micro,
        vn.parse_decimal_micro,
        field,
        minimum=vx.MIN_PERIOD_MICRO_DAYS,
        maximum=vx.MAX_PERIOD_MICRO_DAYS,
    )


def _series_arrays(rows: list[Row]) -> tuple[list[float], list[float], list[float], datetime]:
    """Times in days from the first velocity, values, and sigmas."""
    moments = [parse_datetime(str(row["observed_at"]), "observed_at") for row in rows]
    origin = moments[0]
    times = [(moment - origin).total_seconds() / 86_400.0 for moment in moments]
    values = [float(row["velocity_milli_m_s"]) for row in rows]
    sigmas = [float(row["uncertainty_milli_m_s"]) for row in rows]
    return times, values, sigmas, origin


def periodogram(
    store: Store,
    *,
    target_code: str,
    candidate_code: str | None = None,
    min_period_days: str | int | None = None,
    min_period_micro_days: int | None = None,
    max_period_days: str | int | None = None,
    max_period_micro_days: int | None = None,
    oversample: int = vx.DEFAULT_OVERSAMPLE,
    top: int = vx.DEFAULT_TOP_PEAKS,
) -> dict[str, object]:
    """Top Lomb-Scargle peaks for a target's RV series."""
    rows = rv_series(store, target_code, candidate_code)
    count = len(rows)
    if count < vx.MIN_PERIODOGRAM_OBSERVATIONS:
        raise state(
            "insufficient_observations",
            f"periodogram needs at least {vx.MIN_PERIODOGRAM_OBSERVATIONS} "
            f"velocities; target {target_code} has {count}",
        )
    if count > vx.MAX_PERIODOGRAM_OBSERVATIONS:
        raise state(
            "too_many_observations",
            f"periodogram judges at most {vx.MAX_PERIODOGRAM_OBSERVATIONS} "
            f"velocities; target {target_code} has {count}",
        )
    min_period = _period_bound(min_period_days, min_period_micro_days, "min_period_days")
    max_period = _period_bound(max_period_days, max_period_micro_days, "max_period_days")
    if min_period >= max_period:
        raise refuse(
            "invalid_period_range",
            f"min_period_days {vn.format_micro(min_period)} must be below "
            f"max_period_days {vn.format_micro(max_period)}",
        )
    oversample = vn.require_int(oversample, "oversample", minimum=1, maximum=vx.MAX_OVERSAMPLE)
    top = vn.require_int(top, "top", minimum=1, maximum=vx.MAX_TOP_PEAKS)
    times, values, sigmas, _origin = _series_arrays(rows)
    if times[-1] - times[0] <= 0:
        raise state(
            "insufficient_baseline", "all velocities share one instant; no period is measurable"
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
        noun="velocities",
    )
    peaks: list[Row] = [
        {
            "rank": rank,
            "period_micro_days": peak.period_micro_days,
            "period_days": vn.format_micro(peak.period_micro_days),
            "frequency_micro_cycles_per_day": peak.frequency_micro_cycles_per_day,
            "power_milli": peak.power_milli,
            "power": vn.format_milli(peak.power_milli),
            "semi_amplitude_milli_m_s": peak.semi_amplitude_milli,
            "semi_amplitude_m_s": vn.format_milli(peak.semi_amplitude_milli),
            "phase_of_maximum_milli": peak.phase_of_maximum_milli,
            "false_alarm_ppm": peak.false_alarm_ppm,
            "log10_false_alarm_milli": peak.log10_false_alarm_milli,
        }
        for rank, peak in enumerate(result.peaks, start=1)
    ]
    return {
        "target_code": target_code,
        "candidate_code": candidate_code,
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
        "records": peaks,
        "total": len(peaks),
    }


def phase_fold(
    store: Store,
    *,
    target_code: str,
    candidate_code: str | None = None,
    period_days: str | int | None = None,
    period_micro_days: int | None = None,
    epoch_at: str | None = None,
    bins: int = vx.DEFAULT_PHASE_BINS,
) -> dict[str, object]:
    """Exact binned phase fold of a target's RV series at one period."""
    rows = rv_series(store, target_code, candidate_code)
    if not rows:
        raise state("insufficient_observations", f"target {target_code} has no radial velocities")
    period = _period_bound(period_days, period_micro_days, "period_days")
    bins = vn.require_int(bins, "bins", minimum=vx.MIN_PHASE_BINS, maximum=vx.MAX_PHASE_BINS)
    moments = [parse_datetime(str(row["observed_at"]), "observed_at") for row in rows]
    epoch = parse_datetime(epoch_at, "epoch_at") if epoch_at else moments[0]
    folded = phase_bins(
        moments,
        [int(row["velocity_milli_m_s"]) for row in rows],
        [int(row["uncertainty_milli_m_s"]) for row in rows],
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
            "mean_milli_m_s": record["mean_milli"],
            "weighted_mean_milli_m_s": record["weighted_mean_milli"],
            "min_milli_m_s": record["min_milli"],
            "max_milli_m_s": record["max_milli"],
        }
        for record in folded
    ]
    return {
        "target_code": target_code,
        "candidate_code": candidate_code,
        "period_micro_days": period,
        "period_days": vn.format_micro(period),
        "epoch_at": epoch.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "bins": bins,
        "observation_count": len(rows),
        "records": records,
        "total": bins,
    }
