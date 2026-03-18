"""Shared Lomb-Scargle period search for unevenly sampled series.

Radial velocities and photometric magnitudes are the same shape
of problem, so the generalised (floating-mean, weighted)
Lomb-Scargle of Zechmeister & Kürster lives here once: at each
trial frequency a sinusoid plus constant is fit by weighted
least squares with weights ``1/sigma^2``, and power is the
fractional chi-square reduction, in [0, 1]. Direct
O(observations * frequencies) evaluation, no FFT shortcut;
callers cap both factors and their product, and a grid beyond
the budget is refused with the arithmetic shown. The frequency
step is ``1 / (oversample * baseline)``. False-alarm figures
are an honest approximation over roughly independent
frequencies -- an ordering, not a calibrated probability.
Peaks are local maxima separated by one resolution element;
semi-amplitude assumes a sinusoid and bounds the true
excursion from below. Phase folding lives in ``phase_folding``.

Grid, caps, and refusal arithmetic
---------------------------------
The frequency grid step is set by the baseline and the
oversample factor, and the total work is observations times
frequencies. Both factors are capped, and a request beyond the
budget is refused with the arithmetic shown -- how many
frequencies, how many observations, what the product would be
-- so the operator can narrow the period range or lower the
oversample informedly instead of guessing. Silent grid
coarsening would be worse: a peak missed because the grid was
quietly thinned looks exactly like a star with no period.

What a peak is
--------------
Peaks are local maxima separated by at least one resolution
element, ranked by power, each with its semi-amplitude and
phase of maximum from the sinusoid fit at that frequency. The
semi-amplitude assumes a sinusoid; for an eclipsing or
eccentric signal it understates the true excursion, and the
payload's method note says so. The false-alarm figures are an
approximation over roughly independent frequencies -- an
ordering of how surprising a peak is, not a calibrated
probability -- and they are labelled an approximation wherever
they appear, because a false-alarm probability quoted without
its assumptions is how noise gets published as a planet.

Determinism of the grid
-----------------------
The trial frequencies are a deterministic function of the
baseline, bounds, and oversample factor, so the same series
searched twice yields the same peaks to the milli-unit. There
is no random restarts, no adaptive refinement with hidden
state, and no dependence on wall-clock or platform float
library beyond the sinusoid fit itself. Reproducibility of a
period claim starts with the grid being a function, not a
sample.

Weights are inverse variance, stated
-----------------------------------
Points with smaller uncertainties pull the sinusoid fit harder,
by inverse variance, and the method note says so. An unweighted
search would let the noisiest points -- often the ones taken
through cloud -- vote equally with the best, and the peak list
would reflect the weather as much as the star.

Constant series are refused honestly
-----------------------------------
A series with no variance has no period, and the search says
so with a typed refusal rather than returning a peak list of
numerical noise ranked by rounding. The noun in the message is
the caller's -- velocities or points -- so the refusal reads
in the operator's own terms.

Power is a fraction, reported in milli-units
-------------------------------------------
Peak power is the fractional chi-square reduction, between
zero and one, reported in milli-units like every other exact
quantity. A power of 900 milli is a sinusoid explaining ninety
percent of the weighted variance, stated without float
formatting ambiguity.
"""






from __future__ import annotations

import math
from dataclasses import dataclass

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
