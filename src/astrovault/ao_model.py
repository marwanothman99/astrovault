"""Adaptive-optics performance model: Maréchal Strehl and error budgets.

The model is the standard planning arithmetic of adaptive optics,
stated honestly as approximation. The Maréchal approximation relates
Strehl ratio ``S`` to residual wavefront error ``sigma`` at
wavelength ``lambda`` by ``S ~= exp(-(2*pi*sigma/lambda)**2)``. It
is accurate while the residual is a small fraction of the wavelength
(the usual rule is ``sigma < lambda/10`` for percent-level accuracy,
degrading gracefully to about ``lambda/5``); beyond that the true
Strehl depends on the spatial structure of the residual, which a
single rms number does not carry, and this module says so in every
payload (``marechal_reliable``) instead of printing a confident
number. The inverse -- the largest residual that still reaches a
target Strehl -- floors to whole nanometres, so the stated residual
never promises a Strehl the approximation would not deliver.

An error budget combines independent terms by root-sum-square:
fitting, temporal, measurement, aliasing, and anisoplanatism errors
add in variance, not in amplitude, when they are statistically
independent. The total is the exact integer square root of the
summed squares, rounded to the nearest nanometre (a tie is
arithmetically impossible for integer inputs, since ``(r + 1/2)**2``
is never an integer). The dominant term is the largest single term,
ties broken by declared order, because the dominant term is where
the next engineering effort belongs.

Fitting error scales with actuator count as ``N**(-5/12)``: actuator
spacing shrinks as ``1/sqrt(N)`` over a fixed pupil, fitting
variance scales as ``(spacing/r0)**(5/3)`` under Kolmogorov
turbulence, and rms is the square root of variance. The calculator
therefore scales a measured or budgeted fitting error from a
reference actuator count to a proposed one, rounding to the nearest
nanometre. It assumes the same pupil, the same ``r0``, and the same
influence-function geometry; a different telescope or site needs its
own reference measurement, and the payload names that assumption.

All inputs are exact integers (nanometres, basis points, actuator
counts); floats appear only inside the exponential, logarithm, and
power evaluations and round to the stated integer unit at the
boundary. Nothing here reads or writes the database: the reports
take the store argument the CLI shape requires and ignore it, so
the same arithmetic serves stored budgets and stated what-ifs alike.

Why the approximation is labelled, not hidden
---------------------------------------------
Every Strehl number this module prints could be mistaken for a
measurement by a reader who skips the field names, so the payload
carries the approximation statement and a reliability flag beside
the number itself. The flag boundary at a fifth of the wavelength
is a planning convention, not a cliff: the Maréchal estimate
degrades smoothly as the residual grows, and two systems on either
side of the boundary are not suddenly incomparable. What the flag
prevents is the quieter failure -- a residual comparable to the
wavelength producing a precise-looking Strehl that the underlying
formula cannot support, then entering a proposal as if measured.

Rounding directions are safety directions
----------------------------------------
Predicted Strehl rounds to nearest because it is an estimate read
for comparison. Required residual floors because it is a budget a
design must meet, and rounding it up would promise a target the
arithmetic does not deliver. Fitting error rounds to nearest
because it scales a stated reference, and either neighbour is an
honest statement of the same uncertainty. The root-sum-square total
rounds to nearest with exact integer comparison, so a budget total
never depends on binary floating-point representation. Each
direction is chosen by what the number will be used for, and stated
here so a future change has to argue with the reason, not just the
code.

What the model does not claim
-----------------------------
The Maréchal approximation treats the residual as a single rms
number, blind to its spatial spectrum. Two systems with equal rms
but different spectra -- one dominated by tip-tilt jitter, one by
high-order fitting error -- produce different point-spread functions
and different science outcomes at the same predicted Strehl. The
model is therefore a budgeting and comparison tool, not a
substitute for measured Strehl, and the performance registry stores
measurements precisely so the approximation never has to pretend to
be one. Fitting-error scaling likewise assumes the pupil, the
Fried parameter, and the influence-function geometry stay fixed
while actuator count changes; a redesign that changes all four must
restate its reference rather than scale the old one.

Basis points are the Strehl unit everywhere
------------------------------------------
Strehl is stated, stored, predicted, and averaged in basis points
of unity, so a measured 7216 and a predicted 7216 are the same
kind of number and their delta needs no conversion. Percent
spellings exist at the boundary for humans, with two decimal places
matching the basis-point resolution exactly: any percent an
operator can type is a whole number of basis points, and any basis
point count echoes as an exact percent. No rounding hides in the
conversion in either direction.

Reliability is a flag, not a refusal
------------------------------------
A residual beyond the reliable Maréchal range still produces a
predicted Strehl, flagged unreliable, rather than refusing to
answer. During commissioning, large residuals are the reality being
measured, and a calculator that refuses exactly when the system is
performing badly would be abandoned for a spreadsheet. The flag
carries the warning; the number carries the planning value.

Fitting scaling states its reference
------------------------------------
The fitting report echoes the reference error and both actuator
counts beside the scaled result, so a reader can see the
assumption the number rests on. A bare scaled value, detached from
its reference, would look like a measurement of the new system
rather than a projection from the old one.

The inverse floors, the forward rounds
--------------------------------------
Required residual floors because it is a budget to meet; predicted
Strehl rounds to nearest because it is an estimate to compare. The
asymmetry is intentional and documented at both functions.

Zero residual predicts perfect Strehl
------------------------------------
A residual of zero predicts 10000 basis points exactly, and a
target of 10000 requires zero residual; the endpoints are exact,
not asymptotic, in the integer arithmetic.

Target Strehl of zero is refused
--------------------------------
No residual achieves it and no budget should aim at it; the
refusal names the bound instead of dividing by zero.

Reliability boundary is a fifth of the wavelength
-------------------------------------------------
A planning convention, stated wherever the flag appears.

Approximations are labelled
---------------------------
Every predicted Strehl carries its reliability flag.

Rounding directions are safety directions
-----------------------------------------
Budgets floor, estimates round, totals use exact integer roots.
"""

from __future__ import annotations

import math
from collections.abc import Mapping

from astrovault import validation_numbers as vn
from astrovault import vocab_ao as va
from astrovault.ao_common import format_bps_percent
from astrovault.errors import refuse
from astrovault.exact_quantities import reject_unknown_fields, scaled_quantity, stated
from astrovault.store import Store

_APPROXIMATION = (
    "Marechal approximation S ~= exp(-(2*pi*sigma/lambda)^2); "
    "reliable while residual rms is a small fraction of wavelength"
)
_FITTING_ASSUMPTION = (
    "fitting rms scales as actuators^(-5/12) at fixed pupil, r0, "
    "and influence-function geometry (Kolmogorov turbulence)"
)


def _bounded(value: int | None, field: str, bounds: tuple[int, int]) -> int:
    return vn.require_int(value, field, minimum=bounds[0], maximum=bounds[1])


def predicted_strehl_bps(residual_nm: int, wavelength_nm: int) -> int:
    """Maréchal Strehl in basis points for a residual rms, rounded."""
    residual = _bounded(residual_nm, "residual_rms_nm", (va.MIN_RESIDUAL_NM, va.MAX_RESIDUAL_NM))
    wavelength = _bounded(
        wavelength_nm, "wavelength_nm", (va.MIN_WAVELENGTH_NM, va.MAX_WAVELENGTH_NM)
    )
    phase = 2.0 * math.pi * residual / wavelength
    return round(math.exp(-(phase * phase)) * 10_000)


def marechal_reliable(residual_nm: int, wavelength_nm: int) -> bool:
    """Whether the residual is within the approximation's honest range.

    Five times the residual at or below the wavelength keeps the
    Maréchal estimate in its planning-grade regime; beyond that the
    payload still reports the number, flagged unreliable.
    """
    return 5 * residual_nm <= wavelength_nm


def required_residual_nm(target_strehl_bps: int, wavelength_nm: int) -> int:
    """Largest whole-nanometre residual reaching a target Strehl.

    The analytic inverse of the Maréchal approximation, floored so
    the stated residual delivers at least the target under the same
    approximation. A target of perfection needs zero residual; a
    target of zero is refused, since every residual reaches it and
    the inverse is unbounded.
    """
    target = _bounded(target_strehl_bps, "target_strehl_bps", (1, va.MAX_STREHL_BPS))
    wavelength = _bounded(
        wavelength_nm, "wavelength_nm", (va.MIN_WAVELENGTH_NM, va.MAX_WAVELENGTH_NM)
    )
    if target == va.MAX_STREHL_BPS:
        return 0
    exact = wavelength / (2.0 * math.pi) * math.sqrt(-math.log(target / 10_000))
    return math.floor(exact)


def fitting_error_nm(reference_fitting_nm: int, reference_actuators: int, actuators: int) -> int:
    """Fitting rms scaled between actuator counts, nearest nanometre."""
    reference = _bounded(
        reference_fitting_nm, "reference_fitting_nm", (va.MIN_TERM_NM, va.MAX_TERM_NM)
    )
    before = _bounded(
        reference_actuators, "reference_actuators", (va.MIN_ACTUATORS, va.MAX_ACTUATORS)
    )
    after = _bounded(actuators, "actuators", (va.MIN_ACTUATORS, va.MAX_ACTUATORS))
    return int(round(reference * (before / after) ** (5.0 / 12.0)))


def rss_total_nm(terms: Mapping[str, int]) -> int:
    """Root-sum-square of declared budget terms, nearest nanometre.

    Exact integer arithmetic: the summed squares are an integer, its
    floor root is exact, and the rounding comparison against
    ``r*r + r`` decides the nearest neighbour without a float.
    """
    squares = sum(
        _bounded(terms[term], f"{term}_nm", (va.MIN_TERM_NM, va.MAX_TERM_NM)) ** 2
        for term in va.BUDGET_TERMS
    )
    root = math.isqrt(squares)
    return root + 1 if squares - root * root > root else root


def dominant_term(terms: Mapping[str, int]) -> str:
    """The largest budget term; ties break by declared order."""
    return max(va.BUDGET_TERMS, key=lambda term: (terms[term], -va.BUDGET_TERMS.index(term)))


def budget_terms(values: Mapping[str, object]) -> dict[str, int]:
    """The five declared terms from a row or stated mapping, validated."""
    return {
        term: _bounded(
            values.get(f"{term}_nm"),  # type: ignore[arg-type]
            f"{term}_nm",
            (va.MIN_TERM_NM, va.MAX_TERM_NM),
        )
        for term in va.BUDGET_TERMS
    }


def predict_report(
    store: Store | None = None,
    *,
    residual_rms_nm: int | None = None,
    wavelength_nm: int | None = None,
) -> dict[str, object]:
    """Predicted Strehl for a stated residual and wavelength."""
    residual = _bounded(
        residual_rms_nm, "residual_rms_nm", (va.MIN_RESIDUAL_NM, va.MAX_RESIDUAL_NM)
    )
    wavelength = _bounded(
        wavelength_nm, "wavelength_nm", (va.MIN_WAVELENGTH_NM, va.MAX_WAVELENGTH_NM)
    )
    strehl = predicted_strehl_bps(residual, wavelength)
    return {
        "residual_rms_nm": residual,
        "wavelength_nm": wavelength,
        "predicted_strehl_bps": strehl,
        "predicted_strehl_percent": format_bps_percent(strehl),
        "marechal_reliable": marechal_reliable(residual, wavelength),
        "approximation": _APPROXIMATION,
    }


def required_residual_report(
    store: Store | None = None,
    *,
    wavelength_nm: int | None = None,
    **quantities: object,
) -> dict[str, object]:
    """Residual budget for a target Strehl, either spelling."""
    reject_unknown_fields(quantities, ("target_strehl_percent", "target_strehl_bps"))
    if not stated(quantities, "target_strehl_percent", "target_strehl_bps"):
        raise refuse("blank_field", "target_strehl_percent is required")
    target = scaled_quantity(
        quantities,
        "target_strehl_percent",
        "target_strehl_bps",
        (1, va.MAX_STREHL_BPS),
        vn.parse_percent_bps,
    )
    wavelength = _bounded(
        wavelength_nm, "wavelength_nm", (va.MIN_WAVELENGTH_NM, va.MAX_WAVELENGTH_NM)
    )
    required = required_residual_nm(target, wavelength)
    return {
        "target_strehl_bps": target,
        "target_strehl_percent": format_bps_percent(target),
        "wavelength_nm": wavelength,
        "required_residual_rms_nm": required,
        "predicted_strehl_bps_at_required": predicted_strehl_bps(required, wavelength),
        "marechal_reliable": marechal_reliable(required, wavelength),
        "approximation": _APPROXIMATION,
    }


def fitting_report(
    store: Store | None = None,
    *,
    reference_fitting_nm: int | None = None,
    reference_actuators: int | None = None,
    actuators: int | None = None,
    wavelength_nm: int | None = None,
) -> dict[str, object]:
    """Fitting error at a proposed actuator count, with Strehl context."""
    scaled = fitting_error_nm(
        reference_fitting_nm,  # type: ignore[arg-type]
        reference_actuators,  # type: ignore[arg-type]
        actuators,  # type: ignore[arg-type]
    )
    reference, before, after = reference_fitting_nm, reference_actuators, actuators
    report: dict[str, object] = {
        "reference_fitting_nm": reference,
        "reference_actuators": before,
        "actuators": after,
        "fitting_nm": scaled,
        "assumption": _FITTING_ASSUMPTION,
    }
    if wavelength_nm is not None:
        wavelength = _bounded(
            wavelength_nm, "wavelength_nm", (va.MIN_WAVELENGTH_NM, va.MAX_WAVELENGTH_NM)
        )
        report["wavelength_nm"] = wavelength
        report["fitting_only_strehl_bps"] = predicted_strehl_bps(scaled, wavelength)
    return report
