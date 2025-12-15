"""Lomb-Scargle periodogram and phase folding for RV series.

The periodogram is the generalised (floating-mean, weighted)
Lomb-Scargle of Zechmeister & Kürster: at each trial frequency a
sinusoid plus constant is fit by weighted least squares with
weights ``1/sigma^2``, and power is the fractional chi-square
reduction, in [0, 1]. It is a direct O(observations * frequencies)
evaluation in pure Python — no FFT shortcut, no approximation of
the sums — so both factors and their product are capped in
``vocab_exoplanets`` and a grid beyond the budget is refused with
the arithmetic shown, never silently coarsened. The frequency step
is ``1 / (oversample * baseline)``.

False-alarm probabilities are an honest approximation: the
single-frequency tail ``(1 - power) ** ((n - 3) / 2)`` raised over
``M`` roughly independent frequencies (``M`` = frequency range *
baseline). Window-function aliases, correlated noise, and
non-sinusoidal signals all move the true rate; treat the figure as
an ordering, not a calibrated probability.

Phase folding is exact: instants are minute-aligned and the period
is integer micro-days, so a phase is an exact rational and bin
assignment is integer arithmetic. Bin means are exact (unweighted
and inverse-variance weighted), rounded half-even to milli-m/s.

Grid choice is the caller's scientific decision, bounded but
not second-guessed: the period range should bracket the
signal, and the oversample factor trades compute for peak
resolution at roughly five points per resolution element by
default. A peak narrower than the grid step can be missed or
under-powered, which is why the payload reports the frequency
count and baseline — the reader can judge whether the grid
could have seen the claimed period. Peaks are local maxima
separated by at least one resolution element (1/baseline), so
the top list is distinct candidate periods rather than five
samples of one peak's shoulder; aliases at one day and one
year will still appear as separate peaks when the sampling
creates them, and recognising them is the astronomer's job,
aided by phase folding each candidate. Power is normalised so
1.0 is a perfect sinusoid-plus-constant explanation; eccentric
or multi-planet signals spread power across harmonics and
peaks, and a modest top power with a clean phase fold can be
more convincing than a high power driven by two outliers.
Phase bins report counts beside means so an empty or singleton
bin is never mistaken for a measurement.

Numerical honesty: the centred-sums formulation is stable for
the series sizes admitted here, but it is still float64
trigonometry over day-scale times; a period quoted to the
micro-day from the peak grid is a grid location, not a
measurement uncertainty, and refining it belongs to a
nonlinear fit Astrovault does not pretend to perform. The
semi-amplitude inherits the same caveat and additionally
assumes the signal is sinusoidal — an eccentric orbit's
velocity curve peaks higher than its fitted sinusoid, so the
reported amplitude is a lower bound on the true excursion.
Phase of maximum is relative to the first velocity in the
series; comparing phases between two series with different
first instants without converting through the period is a
category error the payload cannot prevent, only document.
"""

from __future__ import annotations

import math
from datetime import datetime
from fractions import Fraction

from astrovault import validation_numbers as vn
from astrovault import vocab_exoplanets as vx
from astrovault.errors import refuse, state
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
    """Times in days from the first velocity, values, and sigmas.

    The origin is the first observation, so phases reported
    for peaks are relative to that instant; the payload does
    not hide the convention, and phase folding takes its own
    explicit epoch when the caller wants another reference.
    """
    moments = [parse_datetime(str(row["observed_at"]), "observed_at") for row in rows]
    origin = moments[0]
    times = [(moment - origin).total_seconds() / 86_400.0 for moment in moments]
    values = [float(row["velocity_milli_m_s"]) for row in rows]
    sigmas = [float(row["uncertainty_milli_m_s"]) for row in rows]
    return times, values, sigmas, origin


def _fit_at(
    frequency: float,
    times: list[float],
    values: list[float],
    weights: list[float],
    mean: float,
    variance: float,
) -> tuple[float, float, float]:
    """(power, semi-amplitude milli-m/s, phase of maximum) at a frequency.

    Weights sum to 1. The fitted model is
    ``a*cos(omega t) + b*sin(omega t) + c`` with the constant
    floated out by centring; semi-amplitude is ``sqrt(a^2+b^2)``
    and phase is where the model peaks, as a fraction of the
    cycle from the series origin. A degenerate frequency (every
    sample at the same phase) fits nothing and returns zeros.
    """
    omega = 2.0 * math.pi * frequency
    cos_sum = sin_sum = 0.0
    y_cos = y_sin = 0.0
    cos_cos = sin_sin = cos_sin = 0.0
    for time, value, weight in zip(times, values, weights, strict=True):
        cosine = math.cos(omega * time)
        sine = math.sin(omega * time)
        cos_sum += weight * cosine
        sin_sum += weight * sine
        y_cos += weight * value * cosine
        y_sin += weight * value * sine
        cos_cos += weight * cosine * cosine
        sin_sin += weight * sine * sine
        cos_sin += weight * cosine * sine
    cc = cos_cos - cos_sum * cos_sum
    ss = sin_sin - sin_sum * sin_sum
    cs = cos_sin - cos_sum * sin_sum
    yc = y_cos - mean * cos_sum
    ys = y_sin - mean * sin_sum
    determinant = cc * ss - cs * cs
    if determinant <= 1e-15:
        return 0.0, 0.0, 0.0
    reduction = (ss * yc * yc - 2.0 * cs * yc * ys + cc * ys * ys) / determinant
    power = max(0.0, min(1.0, reduction / variance))
    cos_coeff = (ss * yc - cs * ys) / determinant
    sin_coeff = (cc * ys - cs * yc) / determinant
    amplitude = math.hypot(cos_coeff, sin_coeff)
    phase = (math.atan2(sin_coeff, cos_coeff) / (2.0 * math.pi)) % 1.0
    return power, amplitude, phase


def _false_alarm(power: float, count: int, independent: float) -> tuple[int, int]:
    """(false-alarm ppm, log10 false-alarm milli) — see module docstring."""
    log_single = ((count - 3) / 2.0) * math.log1p(-min(power, 1.0 - 1e-12))
    single = math.exp(max(log_single, -800.0))  # may underflow to 0
    false_alarm = -math.expm1(independent * math.log1p(-single)) if single < 1.0 else 1.0
    if false_alarm > 0.0:
        log10_false_alarm = math.log10(false_alarm)
    else:  # underflowed: the log form still orders the peak honestly
        log10_false_alarm = math.log10(independent) + log_single / math.log(10.0)
    return round(false_alarm * 1_000_000), round(log10_false_alarm * 1000)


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
    baseline = times[-1] - times[0]
    if baseline <= 0:
        raise state(
            "insufficient_baseline", "all velocities share one instant; no period is measurable"
        )
    frequency_low = vx.MICRO_DAYS_PER_DAY / max_period
    frequency_high = vx.MICRO_DAYS_PER_DAY / min_period
    step = 1.0 / (oversample * baseline)
    frequency_count = int((frequency_high - frequency_low) / step) + 1
    if frequency_count > vx.MAX_PERIODOGRAM_FREQUENCIES or (
        count * frequency_count > vx.MAX_PERIODOGRAM_WORK
    ):
        raise refuse(
            "periodogram_grid_too_large",
            f"grid of {frequency_count} frequencies over {count} velocities "
            f"exceeds the declared budget ({vx.MAX_PERIODOGRAM_FREQUENCIES} "
            f"frequencies, {vx.MAX_PERIODOGRAM_WORK} evaluations); narrow the "
            "period range or lower the oversample factor",
        )
    raw_weights = [1.0 / (sigma * sigma) for sigma in sigmas]
    weight_total = sum(raw_weights)
    weights = [weight / weight_total for weight in raw_weights]
    mean = sum(w * v for w, v in zip(weights, values, strict=True))
    variance = sum(w * v * v for w, v in zip(weights, values, strict=True)) - mean * mean
    if variance <= 0:
        raise state("constant_series", "all velocities are identical; no period is measurable")
    fits = [
        _fit_at(frequency_low + index * step, times, values, weights, mean, variance)
        for index in range(frequency_count)
    ]
    powers = [fit[0] for fit in fits]
    independent = max(1.0, (frequency_high - frequency_low) * baseline)
    resolution = 1.0 / baseline
    local_maxima = [
        index
        for index, power in enumerate(powers)
        if (index == 0 or power >= powers[index - 1])
        and (index == frequency_count - 1 or power >= powers[index + 1])
    ]
    chosen: list[int] = []
    for index in sorted(local_maxima, key=lambda i: -powers[i]):
        frequency = frequency_low + index * step
        if all(abs(frequency - (frequency_low + other * step)) >= resolution for other in chosen):
            chosen.append(index)
        if len(chosen) == top:
            break
    peaks: list[Row] = []
    for rank, index in enumerate(chosen, start=1):
        frequency = frequency_low + index * step
        power = powers[index]
        period_micro = round(vx.MICRO_DAYS_PER_DAY / frequency)
        false_alarm_ppm, log10_milli = _false_alarm(power, count, independent)
        peaks.append(
            {
                "rank": rank,
                "period_micro_days": period_micro,
                "period_days": vn.format_micro(period_micro),
                "frequency_micro_cycles_per_day": round(frequency * 1_000_000),
                "power_milli": round(power * 1000),
                "power": vn.format_milli(round(power * 1000)),
                "semi_amplitude_milli_m_s": round(fits[index][1]),
                "semi_amplitude_m_s": vn.format_milli(round(fits[index][1])),
                "phase_of_maximum_milli": round(fits[index][2] * 1000) % 1000,
                "false_alarm_ppm": false_alarm_ppm,
                "log10_false_alarm_milli": log10_milli,
            }
        )
    return {
        "target_code": target_code,
        "candidate_code": candidate_code,
        "observation_count": count,
        "baseline_milli_days": round(baseline * 1000),
        "min_period_days": vn.format_micro(min_period),
        "max_period_days": vn.format_micro(max_period),
        "oversample": oversample,
        "frequency_count": frequency_count,
        "independent_frequencies_milli": round(independent * 1000),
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
    epoch = (
        parse_datetime(epoch_at, "epoch_at")
        if epoch_at
        else parse_datetime(str(rows[0]["observed_at"]), "observed_at")
    )
    period_us = period * 86_400
    grouped: list[list[Row]] = [[] for _ in range(bins)]
    for row in rows:
        moment = parse_datetime(str(row["observed_at"]), "observed_at")
        delta = moment - epoch
        delta_us = (delta.days * 86_400 + delta.seconds) * 1_000_000 + delta.microseconds
        grouped[((delta_us % period_us) * bins) // period_us].append(row)
    records: list[Row] = []
    for index, members in enumerate(grouped):
        velocities = [int(member["velocity_milli_m_s"]) for member in members]
        weighted: int | None = None
        if members:
            numerator = sum(
                (
                    Fraction(
                        int(member["velocity_milli_m_s"]),
                        int(member["uncertainty_milli_m_s"]) ** 2,
                    )
                    for member in members
                ),
                Fraction(0),
            )
            denominator = sum(
                (Fraction(1, int(member["uncertainty_milli_m_s"]) ** 2) for member in members),
                Fraction(0),
            )
            mean = numerator / denominator
            weighted = vn.round_half_even_div(mean.numerator, mean.denominator)
        records.append(
            {
                "bin": index,
                "phase_start_milli": index * 1000 // bins,
                "phase_end_milli": (index + 1) * 1000 // bins,
                "count": len(members),
                "mean_milli_m_s": (
                    vn.round_half_even_div(sum(velocities), len(velocities)) if velocities else None
                ),
                "weighted_mean_milli_m_s": weighted,
                "min_milli_m_s": min(velocities) if velocities else None,
                "max_milli_m_s": max(velocities) if velocities else None,
            }
        )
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
