"""Shared Lomb-Scargle period search and exact phase folding.

Radial velocities and photometric magnitudes are the same shape
of problem -- unevenly sampled values with uncertainties -- so
the generalised (floating-mean, weighted) Lomb-Scargle of
Zechmeister & Kürster lives here once: at each trial frequency a
sinusoid plus constant is fit by weighted least squares with
weights ``1/sigma^2``, and power is the fractional chi-square
reduction, in [0, 1]. It is a direct O(observations *
frequencies) evaluation in pure Python, no FFT shortcut, so
callers cap both factors and their product and a grid beyond the
budget is refused with the arithmetic shown, never silently
coarsened. The frequency step is ``1 / (oversample * baseline)``.

False-alarm probabilities are an honest approximation: the
single-frequency tail ``(1 - power) ** ((n - 3) / 2)`` raised
over ``M`` roughly independent frequencies (``M`` = frequency
range * baseline). Window-function aliases, correlated noise,
and non-sinusoidal signals all move the true rate; treat the
figure as an ordering, not a calibrated probability.

Phase folding is exact: instants are minute-aligned in practice
and the period is integer micro-days, so bin assignment is
integer arithmetic on microseconds. Bin means are exact
(unweighted and inverse-variance weighted), rounded half-even
to the caller's milli-unit. Peaks are local maxima separated by
at least one resolution element (1/baseline), so the top list
is distinct candidate periods rather than samples of one peak's
shoulder; aliases remain the astronomer's to recognise, aided
by folding each candidate. Semi-amplitude assumes a sinusoid
and is a lower bound on the true excursion of an eccentric or
eclipsing signal.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction

from astrovault import validation_numbers as vn
from astrovault.errors import refuse, state

MICRO_DAYS_PER_DAY = 1_000_000


@dataclass(frozen=True)
class Peak:
    """One periodogram peak, in caller-neutral units."""

    period_micro_days: int
    frequency_micro_cycles_per_day: int
    power_milli: int
    semi_amplitude_milli: int
    phase_of_maximum_milli: int
    false_alarm_ppm: int
    log10_false_alarm_milli: int


@dataclass(frozen=True)
class SearchResult:
    """A completed search: peaks plus the grid that produced them."""

    peaks: tuple[Peak, ...]
    baseline_days: float
    frequency_count: int
    independent_frequencies: float


def _fit_at(
    frequency: float,
    times: list[float],
    values: list[float],
    weights: list[float],
    mean: float,
    variance: float,
) -> tuple[float, float, float]:
    """(power, semi-amplitude, phase of maximum) at one frequency.

    Weights sum to 1. The fitted model is
    ``a*cos(omega t) + b*sin(omega t) + c`` with the constant
    floated out by centring. A degenerate frequency (every sample
    at the same phase) fits nothing and returns zeros.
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
    """(false-alarm ppm, log10 false-alarm milli); see module note."""
    log_single = ((count - 3) / 2.0) * math.log1p(-min(power, 1.0 - 1e-12))
    single = math.exp(max(log_single, -800.0))  # may underflow to 0
    false_alarm = -math.expm1(independent * math.log1p(-single)) if single < 1.0 else 1.0
    if false_alarm > 0.0:
        log10_false_alarm = math.log10(false_alarm)
    else:  # underflowed: the log form still orders the peak honestly
        log10_false_alarm = math.log10(independent) + log_single / math.log(10.0)
    return round(false_alarm * 1_000_000), round(log10_false_alarm * 1000)


def lomb_scargle(
    times: list[float],
    values: list[float],
    sigmas: list[float],
    *,
    min_period_micro_days: int,
    max_period_micro_days: int,
    oversample: int,
    top: int,
    max_frequencies: int,
    max_work: int,
    noun: str,
) -> SearchResult:
    """Top Lomb-Scargle peaks for one unevenly sampled series.

    ``times`` are days from the series origin, ``values`` and
    ``sigmas`` in the caller's milli-unit. The caller guarantees
    a positive baseline and a non-constant series; grid budget
    refusals name the caller's ``noun`` (velocities, points).
    """
    count = len(times)
    baseline = times[-1] - times[0]
    frequency_low = MICRO_DAYS_PER_DAY / max_period_micro_days
    frequency_high = MICRO_DAYS_PER_DAY / min_period_micro_days
    step = 1.0 / (oversample * baseline)
    frequency_count = int((frequency_high - frequency_low) / step) + 1
    if frequency_count > max_frequencies or count * frequency_count > max_work:
        raise refuse(
            "periodogram_grid_too_large",
            f"grid of {frequency_count} frequencies over {count} {noun} "
            f"exceeds the declared budget ({max_frequencies} "
            f"frequencies, {max_work} evaluations); narrow the "
            "period range or lower the oversample factor",
        )
    raw_weights = [1.0 / (sigma * sigma) for sigma in sigmas]
    weight_total = sum(raw_weights)
    weights = [weight / weight_total for weight in raw_weights]
    mean = sum(w * v for w, v in zip(weights, values, strict=True))
    variance = sum(w * v * v for w, v in zip(weights, values, strict=True)) - mean * mean
    if variance <= 0:
        raise state("constant_series", f"all {noun} are identical; no period is measurable")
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
    peaks: list[Peak] = []
    for index in chosen:
        frequency = frequency_low + index * step
        false_alarm_ppm, log10_milli = _false_alarm(powers[index], count, independent)
        peaks.append(
            Peak(
                period_micro_days=round(MICRO_DAYS_PER_DAY / frequency),
                frequency_micro_cycles_per_day=round(frequency * 1_000_000),
                power_milli=round(powers[index] * 1000),
                semi_amplitude_milli=round(fits[index][1]),
                phase_of_maximum_milli=round(fits[index][2] * 1000) % 1000,
                false_alarm_ppm=false_alarm_ppm,
                log10_false_alarm_milli=log10_milli,
            )
        )
    return SearchResult(tuple(peaks), baseline, frequency_count, independent)


def phase_bins(
    moments: list[datetime],
    values: list[int],
    sigmas: list[int],
    *,
    period_micro_days: int,
    epoch: datetime,
    bins: int,
) -> list[dict[str, object]]:
    """Exact binned phase fold: counts beside exact bin means.

    ``values``/``sigmas`` are integer milli-units; means come back
    as ``mean_milli``/``weighted_mean_milli`` for the caller to
    rename into its own unit. Empty bins report null means, never
    a fabricated zero.
    """
    period_us = period_micro_days * 86_400
    grouped: list[list[int]] = [[] for _ in range(bins)]
    for index, moment in enumerate(moments):
        delta = moment - epoch
        delta_us = (delta.days * 86_400 + delta.seconds) * 1_000_000 + delta.microseconds
        grouped[((delta_us % period_us) * bins) // period_us].append(index)
    records: list[dict[str, object]] = []
    for index, members in enumerate(grouped):
        member_values = [values[member] for member in members]
        weighted: int | None = None
        if members:
            numerator = sum((Fraction(values[m], sigmas[m] ** 2) for m in members), Fraction(0))
            denominator = sum((Fraction(1, sigmas[m] ** 2) for m in members), Fraction(0))
            weighted = vn.round_half_even_fraction(numerator / denominator)
        records.append(
            {
                "bin": index,
                "phase_start_milli": index * 1000 // bins,
                "phase_end_milli": (index + 1) * 1000 // bins,
                "count": len(members),
                "mean_milli": (
                    vn.round_half_even_div(sum(member_values), len(member_values))
                    if member_values
                    else None
                ),
                "weighted_mean_milli": weighted,
                "min_milli": min(member_values) if member_values else None,
                "max_milli": max(member_values) if member_values else None,
            }
        )
    return records
