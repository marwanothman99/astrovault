"""Point-lens microlensing model: magnification, thresholds, refit.

The model is the standard point-lens point-source (PSPL)
magnification ``A(u) = (u^2 + 2) / (u * sqrt(u^2 + 4))`` where
``u`` is the lens-source separation in Einstein radii and
``u(t) = sqrt(u0^2 + ((t - t0) / tE)^2)`` for impact parameter
``u0``, peak epoch ``t0``, and Einstein time ``tE``. Known
answers: ``A(1) = 3/sqrt(5) = 1.34164...``, ``A(0.1) =
10.037...``, and ``A`` tends to 1 as ``u`` grows. Blending adds
constant flux: with blend fraction ``b`` of the total baseline
flux, the flux over the source alone is ``A + b/(1-b)`` and
the observed magnitude is ``m_source - 2.5*log10(A + b/(1-b))``.
Finite-source, parallax, and binary-lens effects are not
modelled; residuals against this model are exactly how such
anomalies surface, which is why they are reported per point
rather than absorbed into a richer fit.

Threshold crossings invert the model analytically: the
magnification a threshold magnitude requires inverts through
``u^2 = 2*(A/sqrt(A^2-1) - 1)``, and the crossing offset is
``tE*sqrt(u^2 - u0^2)`` either side of ``t0``. A threshold at
or below baseline brightness is crossed always, and one
brighter than peak is crossed never; both are stated reasons,
not silent empty results.

Refit is a deterministic bounded search, documented as an
approximation: a coarse grid over ``t0`` offsets, ``u0``
multipliers, and ``tE`` multipliers around the stated
parameters, then coordinate-descent pattern refinement with
halving steps. It minimises the same chi-square the residuals
report (predicted magnitudes rounded to milli-magnitudes,
exact integer residuals over stated uncertainties), with
source magnitude and blend held fixed. It is a local search
around the stated solution, not a global optimiser: a stated
solution in the wrong basin refits to that basin's best, and
the reported bounds say where it looked.
Numerical honesty
-----------------
The model works in floats only where the mathematics is
transcendental -- magnification, logarithms, the threshold
inversion -- and rounds back to stored integers before any
comparison that decides state, so two runs cannot disagree
about a chi-square because of float noise. Residuals compare
against the rounded predicted milli-magnitude for the same
reason: the prediction an operator reads is the prediction
the residuals judge. The refit grid is coarse on purpose; it
exists to escape a stated solution that is off by a factor,
while the pattern-search refine does the precise work in
stored units, halving steps until one stored unit is the
quantum. A candidate that merely ties the incumbent never
replaces it, which keeps the search deterministic and biased
toward the operator's stated solution when the data cannot
tell them apart.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from fractions import Fraction

from astrovault import vocab_microlensing as vm

# Coarse-grid declaration for the refit search (see docstring).
_GRID_T0_OFFSETS_TE = (-2.0, -1.5, -1.0, -0.5, -0.25, 0.0, 0.25, 0.5, 1.0, 1.5, 2.0)
_GRID_U0_MULTIPLIERS = (0.25, 0.5, 0.75, 1.0, 1.5, 2.0, 3.0)
_GRID_TE_MULTIPLIERS = (0.5, 0.75, 1.0, 1.5, 2.0)
_REFINE_ROUNDS = 200


@dataclass(frozen=True)
class MicrolensingParams:
    """One PSPL parameter set in stored exact integer units."""

    t0_micro_day: int
    u0_micro: int
    te_milli_days: int
    source_magnitude_milli: int
    blend_bps: int

    @property
    def t0_mjd(self) -> float:
        return self.t0_micro_day / 1_000_000

    @property
    def u0(self) -> float:
        return self.u0_micro / 1_000_000

    @property
    def te_days(self) -> float:
        return self.te_milli_days / 1_000


def magnification(u: float) -> float:
    """PSPL magnification A(u) for separation ``u`` Einstein radii."""
    return (u * u + 2.0) / (u * math.sqrt(u * u + 4.0))


def separation_u(params: MicrolensingParams, mjd: float) -> float:
    """Lens-source separation u(t) at one MJD instant."""
    offset = (mjd - params.t0_mjd) / params.te_days
    return math.hypot(params.u0, offset)


def _blend_ratio(blend_bps: int) -> float:
    """Blend flux over source flux, from the baseline share."""
    return blend_bps / (10_000 - blend_bps)


def flux_factor(params: MicrolensingParams, mjd: float) -> float:
    """Observed flux over the unmagnified source alone at ``mjd``."""
    return magnification(separation_u(params, mjd)) + _blend_ratio(params.blend_bps)


def predicted_magnitude(params: MicrolensingParams, mjd: float) -> float:
    """Predicted observed magnitude (float) at one MJD instant."""
    return params.source_magnitude_milli / 1000 - 2.5 * math.log10(flux_factor(params, mjd))


def predicted_magnitude_milli(params: MicrolensingParams, mjd: float) -> int:
    """Predicted magnitude rounded half-even to milli-magnitudes."""
    return round(predicted_magnitude(params, mjd) * 1000)


def peak_magnitude_milli(params: MicrolensingParams) -> int:
    """Predicted magnitude at t0, the brightest the model reaches."""
    return predicted_magnitude_milli(params, params.t0_mjd)


def baseline_magnitude_milli(params: MicrolensingParams) -> int:
    """Unmagnified total magnitude: source plus blend, A = 1."""
    factor = 1.0 + _blend_ratio(params.blend_bps)
    return round(params.source_magnitude_milli - 2500 * math.log10(factor))


def threshold_crossings(
    params: MicrolensingParams, threshold_magnitude_milli: int
) -> tuple[float, float] | str:
    """MJD pair where the light curve crosses a magnitude threshold.

    Returns the ``(rising, falling)`` MJD instants, or a reason
    string: ``threshold_at_or_below_baseline`` when the event is
    always at least that bright, ``threshold_brighter_than_peak``
    when it never gets there. Equality with peak crosses once,
    at t0, reported as a degenerate pair.
    """
    required = 10 ** ((params.source_magnitude_milli - threshold_magnitude_milli) / 2500)
    required_a = required - _blend_ratio(params.blend_bps)
    if required_a <= 1.0:
        return "threshold_at_or_below_baseline"
    if required_a > magnification(params.u0):
        return "threshold_brighter_than_peak"
    u_squared = 2.0 * (required_a / math.sqrt(required_a * required_a - 1.0) - 1.0)
    offset_days = params.te_days * math.sqrt(max(u_squared - params.u0**2, 0.0))
    return (params.t0_mjd - offset_days, params.t0_mjd + offset_days)


@dataclass(frozen=True)
class LightPoint:
    """One observed point for residuals/refit: MJD, milli-mag, sigma."""

    mjd: float
    magnitude_milli: int
    uncertainty_milli: int


def chi2_fraction(params: MicrolensingParams, points: list[LightPoint]) -> Fraction:
    """Exact chi-square: integer residuals over stated uncertainties."""
    total = Fraction(0)
    for point in points:
        residual = point.magnitude_milli - predicted_magnitude_milli(params, point.mjd)
        total += Fraction(residual * residual, point.uncertainty_milli**2)
    return total


def _clamped(params: MicrolensingParams) -> MicrolensingParams:
    """Parameters held inside the declared stored-unit bounds."""
    return MicrolensingParams(
        t0_micro_day=max(vm.MIN_T0_MICRO_DAY, min(vm.MAX_T0_MICRO_DAY, params.t0_micro_day)),
        u0_micro=max(vm.MIN_U0_MICRO, min(vm.MAX_U0_MICRO, params.u0_micro)),
        te_milli_days=max(vm.MIN_TE_MILLI_DAYS, min(vm.MAX_TE_MILLI_DAYS, params.te_milli_days)),
        source_magnitude_milli=params.source_magnitude_milli,
        blend_bps=params.blend_bps,
    )


@dataclass(frozen=True)
class RefitResult:
    """Refit outcome: fitted parameters and search accounting."""

    params: MicrolensingParams
    chi2_before: Fraction
    chi2_after: Fraction
    evaluations: int
    points: int


def refit(params: MicrolensingParams, points: list[LightPoint]) -> RefitResult:
    """Grid-plus-refine search for (t0, u0, tE); see module docstring.

    Deterministic: grid order, tie-keeping (strict improvement
    only), step halving, and round cap are all declared, so the
    same points against the same stated parameters always refit
    to the same answer. Fitted values are rounded back to the
    stored integer units and re-scored there, so the reported
    chi-square is the stored parameters' chi-square, not a
    float optimum the database cannot hold.
    """
    evaluations = 0

    def score(candidate: MicrolensingParams) -> Fraction:
        nonlocal evaluations
        evaluations += 1
        return chi2_fraction(_clamped(candidate), points)

    best = _clamped(params)
    best_score = score(best)
    chi2_before = best_score

    def consider(candidate: MicrolensingParams) -> bool:
        nonlocal best, best_score
        candidate_score = score(candidate)
        if candidate_score >= best_score:
            return False
        best, best_score = _clamped(candidate), candidate_score
        return True

    for t0_offset in _GRID_T0_OFFSETS_TE:
        for u0_multiplier in _GRID_U0_MULTIPLIERS:
            for te_multiplier in _GRID_TE_MULTIPLIERS:
                consider(
                    replace(
                        params,
                        t0_micro_day=params.t0_micro_day
                        + round(t0_offset * params.te_milli_days * 1000),
                        u0_micro=round(params.u0_micro * u0_multiplier),
                        te_milli_days=round(params.te_milli_days * te_multiplier),
                    )
                )
    steps = [params.te_milli_days * 250, params.u0_micro // 4, params.te_milli_days // 4]
    # Steps are in stored units: t0 micro-days (0.25 tE), u0
    # micro-units, tE milli-days. Halve until every step is one
    # stored unit or the declared round cap is reached.
    for _round in range(_REFINE_ROUNDS):
        improved = False
        for axis in range(3):
            for sign in (1, -1):
                values = [best.t0_micro_day, best.u0_micro, best.te_milli_days]
                values[axis] += sign * max(steps[axis], 1)
                candidate = replace(
                    params, t0_micro_day=values[0], u0_micro=values[1], te_milli_days=values[2]
                )
                improved = consider(candidate) or improved
        if not improved:
            if all(step <= 1 for step in steps):
                break
            steps = [max(step // 2, 1) for step in steps]
    return RefitResult(
        params=best,
        chi2_before=chi2_before,
        chi2_after=best_score,
        evaluations=evaluations,
        points=len(points),
    )
