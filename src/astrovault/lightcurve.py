"""Light-curve variability statistics and classification suggestion.

Statistics are exact where the arithmetic allows: the weighted
mean and chi-square against a constant are Fractions over
integer milli-magnitudes, amplitude is the p95-p5 spread of
exact order statistics, and only the Stetson-like paired index
-- a documented variant pairing consecutive points, in the
spirit of Stetson (1996) -- is a float, reported in milli-units.
Chi-square uses the inverse-variance weighted mean as the
constant, so a series whose uncertainties are honest and whose
star is quiet lands near reduced chi-square one.

Classification is a deterministic heuristic, stated as one in
every payload, with reason codes an operator can audit:
``stable`` when reduced chi-square and amplitude are both small
against the uncertainties, ``eclipsing`` when a strong period
folds into a narrow deep minimum, ``periodic`` when a strong
period with a real semi-amplitude is not narrow, ``irregular``
when the star plainly varies but no period stands up, and
``insufficient-data`` below the declared point floor. Thresholds
live in ``vocab_photometry``; this is a suggestion for follow-up
triage, not a variable-star catalogue entry.

Statistics before classification
--------------------------------
The variability statistics stand alone as a report -- weighted
mean, exact chi-square against a constant, p95-p5 amplitude,
Stetson-like paired index -- because an operator often needs
the numbers without a verdict. Classification consumes the
same statistics plus a period search and a folded-shape check,
and states its reasoning as codes. Keeping the statistics
independent means a disagreement with the classification can
be investigated from the same numbers the classifier saw,
which are included in its payload for exactly that purpose.

The Stetson-like index, honestly labelled
-----------------------------------------
The paired index here is a documented variant in the spirit of
Stetson (1996), pairing consecutive points rather than
simultaneous observations in two filters, and it is named
``stetson_like`` everywhere it appears. Borrowing the name
without the qualifier would claim a literature quantity this
system does not compute; the qualifier and the method note are
the difference between a useful index and a citation error
waiting to happen. It is the one float in the statistics,
reported in milli-units, because its definition involves
signed square roots that exact arithmetic cannot represent --
and that, too, is stated rather than smoothed over.

Determinism
-----------
Classification is a pure function of the stored series and the
declared thresholds: same rows, same verdict, same reasons, on
any machine, forever. There is no model file, no training set,
and no randomness to seed. When the thresholds change, the
vocabulary change is reviewed and changelogged, and verdicts
quoted before the change remain explainable by the thresholds
then in force.

Reason codes are the explanation
--------------------------------
Every verdict carries the codes of the rules that fired, in
the order they were evaluated, so an operator can replay the
decision: too few points, or stable by both measures, or a
period found and a narrow deep minimum, or variable with no
strong period. A verdict without reasons would ask for trust;
a verdict with reasons invites checking, and checking is how
thresholds earn their keep or get revised.

Stable is a verdict with evidence
---------------------------------
A stable verdict reports the chi-square and amplitude that
earned it, so a star classified stable on three points is
visibly different from one stable on three hundred. The
observation count rides in every payload for that reason.

Counts ride with verdicts
-------------------------
Observation count, filter, and instrument restriction are in
every classification payload, because a verdict's weight
depends on the series behind it. The same word, ``stable``,
means different things on eight points and on eight hundred,
and the payload lets the reader tell them apart.

Series selection is stated in payloads
-------------------------------------
Stats and classification payloads name the target, filter, and
instrument restriction they judged, so two verdicts on the same
star in different filters are visibly different questions. A
verdict that did not name its series would invite comparison
across filters as if they were one light curve.

Verdicts name their series
--------------------------
Classification payloads carry target, filter, and count, so a
verdict quoted out of context still says what it judged. The
reason codes then say why, and the statistics say how strongly.
"""

from __future__ import annotations

import math
from fractions import Fraction
from itertools import pairwise

from astrovault import validation_numbers as vn
from astrovault import vocab_photometry as vp
from astrovault.errors import AstrovaultError, state
from astrovault.lightcurve_period import period_search, phase_fold, series_rows
from astrovault.photometry_common import median_milli, percentile_milli
from astrovault.store import Row, Store


def weighted_mean_fraction(values: list[int], sigmas: list[int]) -> Fraction:
    """Inverse-variance weighted mean, exact."""
    numerator = sum(
        (Fraction(value, sigma * sigma) for value, sigma in zip(values, sigmas, strict=True)),
        Fraction(0),
    )
    denominator = sum((Fraction(1, sigma * sigma) for sigma in sigmas), Fraction(0))
    return numerator / denominator


def chi2_fraction(values: list[int], sigmas: list[int]) -> Fraction:
    """Chi-square against the weighted-mean constant, exact."""
    mean = weighted_mean_fraction(values, sigmas)
    return sum(
        (
            Fraction((Fraction(value) - mean) ** 2, sigma * sigma)
            for value, sigma in zip(values, sigmas, strict=True)
        ),
        Fraction(0),
    )


def stetson_paired_index(values: list[int], sigmas: list[int]) -> float:
    """Stetson-like paired index over consecutive points.

    Variant stated plainly: residuals are normalised by their
    uncertainties and scaled by ``sqrt(n / (n - 1))`` as in
    Stetson's delta; consecutive pairs contribute
    ``sign(d_i * d_j) * sqrt(|d_i * d_j|)`` and the index is
    their mean. Correlated excursions (a real variable sampled
    faster than it changes) push it positive; white noise
    hovers near zero. It is not Stetson's J for multi-band
    paired exposures, and the payload name says ``like``.
    """
    count = len(values)
    if count < 2:
        return 0.0
    mean = float(weighted_mean_fraction(values, sigmas))
    scale = math.sqrt(count / (count - 1))
    deltas = [scale * (value - mean) / sigma for value, sigma in zip(values, sigmas, strict=True)]
    total = 0.0
    for first, second in pairwise(deltas):
        product = first * second
        total += math.copysign(math.sqrt(abs(product)), product)
    return total / (count - 1)


def _stats_payload(rows: list[Row], target_code: str, filter_name: str) -> dict[str, object]:
    values = [int(row["magnitude_milli"]) for row in rows]
    sigmas = [int(row["uncertainty_milli"]) for row in rows]
    mean = weighted_mean_fraction(values, sigmas)
    chi2 = chi2_fraction(values, sigmas)
    dof = len(values) - 1
    reduced = chi2 / dof if dof else Fraction(0)
    p5 = percentile_milli(values, 5)
    p95 = percentile_milli(values, 95)
    return {
        "target_code": target_code,
        "filter_name": filter_name,
        "observation_count": len(values),
        "weighted_mean_milli": vn.round_half_even_fraction(mean),
        "weighted_mean": vn.format_milli(vn.round_half_even_fraction(mean)),
        "median_milli": median_milli(values),
        "median_uncertainty_milli": median_milli(sigmas),
        "min_milli": min(values),
        "max_milli": max(values),
        "amplitude_p95_p5_milli": p95 - p5,
        "p5_milli": p5,
        "p95_milli": p95,
        "chi2_milli": vn.round_half_even_fraction(chi2 * 1000),
        "chi2_exact": f"{chi2.numerator}/{chi2.denominator}",
        "degrees_of_freedom": dof,
        "reduced_chi2_milli": vn.round_half_even_fraction(reduced * 1000),
        "stetson_like_milli": round(stetson_paired_index(values, sigmas) * 1000),
        "first_observed_at": rows[0]["observed_at"],
        "last_observed_at": rows[-1]["observed_at"],
    }


def variability_stats(
    store: Store,
    *,
    target_code: str,
    filter_name: str,
    instrument_code: str | None = None,
    include_suspect: bool = False,
) -> dict[str, object]:
    """Exact variability statistics for one light curve."""
    rows = series_rows(store, target_code, filter_name, instrument_code, include_suspect)
    if len(rows) < 2:
        raise state(
            "insufficient_observations",
            f"variability statistics need at least 2 points; "
            f"target {target_code} has {len(rows)} in filter {filter_name}",
        )
    payload = _stats_payload(rows, target_code, filter_name)
    payload["instrument_code"] = instrument_code
    payload["method"] = (
        "weighted-mean chi-square (exact Fraction), p95-p5 order-statistic "
        "amplitude, Stetson-like consecutive-pair index"
    )
    return payload


def _eclipse_shape(
    store: Store, target_code: str, filter_name: str, period_micro_days: int
) -> tuple[bool, int, int]:
    """(narrow deep minimum?, depth milli, narrow bin count) at a period."""
    folded = phase_fold(
        store,
        target_code=target_code,
        filter_name=filter_name,
        period_micro_days=period_micro_days,
        bins=vp.CLASSIFY_PHASE_BINS,
    )
    records = folded["records"]
    assert isinstance(records, list)  # noqa: S101 - phase_fold contract
    means = [int(record["mean_milli"]) for record in records if record["mean_milli"] is not None]
    if len(means) < 4:
        return False, 0, 0
    deepest = max(means)
    baseline = median_milli(means)
    depth = deepest - baseline
    threshold = baseline + (4 * depth) // 5
    narrow = sum(1 for mean in means if mean >= threshold)
    return depth >= vp.ECLIPSE_MIN_DEPTH_MILLI and narrow <= vp.ECLIPSE_NARROW_BINS, depth, narrow


def classify(
    store: Store,
    *,
    target_code: str,
    filter_name: str,
    min_period_days: str | int | None = "0.05",
    max_period_days: str | int | None = "100",
    instrument_code: str | None = None,
    include_suspect: bool = False,
) -> dict[str, object]:
    """Deterministic classification suggestion with reason codes."""
    rows = series_rows(store, target_code, filter_name, instrument_code, include_suspect)
    base: dict[str, object] = {
        "target_code": target_code,
        "filter_name": filter_name,
        "instrument_code": instrument_code,
        "observation_count": len(rows),
        "heuristic_note": (
            "deterministic suggestion for follow-up triage, not a "
            "variable-star catalogue classification"
        ),
    }
    if len(rows) < vp.MIN_PERIOD_SEARCH_POINTS:
        return {
            **base,
            "classification": "insufficient-data",
            "reasons": ["too_few_points"],
            "stats": _stats_payload(rows, target_code, filter_name) if len(rows) >= 2 else None,
            "top_peak": None,
        }
    stats = _stats_payload(rows, target_code, filter_name)
    median_sigma = int(str(stats["median_uncertainty_milli"]))
    amplitude = int(str(stats["amplitude_p95_p5_milli"]))
    reduced = int(str(stats["reduced_chi2_milli"]))
    stable_amplitude = max(
        vp.STABLE_AMPLITUDE_SIGMA_MULTIPLE * median_sigma, vp.STABLE_AMPLITUDE_FLOOR_MILLI
    )
    if reduced <= vp.STABLE_REDUCED_CHI2_MILLI and amplitude <= stable_amplitude:
        return {
            **base,
            "classification": "stable",
            "reasons": ["reduced_chi2_small", "amplitude_within_uncertainties"],
            "stats": stats,
            "top_peak": None,
        }
    try:
        search = period_search(
            store,
            target_code=target_code,
            filter_name=filter_name,
            instrument_code=instrument_code,
            include_suspect=include_suspect,
            min_period_days=min_period_days,
            max_period_days=max_period_days,
            top=1,
        )
    except AstrovaultError as error:
        return {
            **base,
            "classification": "irregular",
            "reasons": ["variable", f"period_search_unavailable:{error.code}"],
            "stats": stats,
            "top_peak": None,
        }
    records = search["records"]
    assert isinstance(records, list) and records  # noqa: S101 - search contract
    top_peak = records[0]
    strong = (
        int(top_peak["power_milli"]) >= vp.PERIODIC_MIN_POWER_MILLI
        and int(top_peak["semi_amplitude_milli"])
        >= vp.PERIODIC_AMPLITUDE_SIGMA_MULTIPLE * median_sigma
    )
    # An eclipsing signal is not sinusoidal, so its Lomb-Scargle
    # power is honestly modest; the narrow-minimum shape check
    # runs at a lower power floor than the periodic rule.
    narrow, depth, narrow_bins = _eclipse_shape(
        store, target_code, filter_name, int(top_peak["period_micro_days"])
    )
    # The folded depth must also carry the whole p95-p5 amplitude:
    # a sinusoid's deepest bin is only half its amplitude deep.
    if narrow and depth >= amplitude and int(top_peak["power_milli"]) >= vp.ECLIPSE_MIN_POWER_MILLI:
        return {
            **base,
            "classification": "eclipsing",
            "reasons": ["period_found", "narrow_deep_minimum"],
            "stats": stats,
            "top_peak": top_peak,
            "eclipse_depth_milli": depth,
            "eclipse_narrow_bins": narrow_bins,
        }
    if not strong:
        return {
            **base,
            "classification": "irregular",
            "reasons": ["variable", "no_strong_period"],
            "stats": stats,
            "top_peak": top_peak,
        }
    return {
        **base,
        "classification": "periodic",
        "reasons": ["strong_period", "broad_phase_variation"],
        "stats": stats,
        "top_peak": top_peak,
    }
