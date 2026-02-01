"""Wavelength-solution drift: candidate against the active solution.

Before activating a fresh arc fit, an operator wants to know how
far it moved from the solution the night's science used. Drift
compares the candidate and the incumbent (the active solution
for the same instrument and configuration, or an explicitly
named solution) at reference pixels across their overlap:
signed shift per pixel (candidate minus incumbent, exact
milli-angstrom), the mean shift (a pure zero-point move), the
maximum absolute shift, and whether that maximum is inside a
stated tolerance. The report is a partial answer — full payload,
exit 1 beyond tolerance — so a cron check after each arc can
alert without parsing.

Reference pixels default to five evenly spaced points across
the overlap, endpoints included; a caller may state up to fifty
milli-pixel positions, each of which must lie inside both
solutions' ranges (drift outside the overlap is extrapolation
wearing a comparison's clothes). Comparing a solution with
itself, or a candidate with no active incumbent and no named
comparison, is refused rather than reported as zero drift.

Choosing reference pixels
-------------------------
Five evenly spaced points, endpoints included, are the
default because drift has shapes: a pure zero-point shift
moves all five equally, a dispersion change fans them out,
and a cubic term bows the middle.  Five points distinguish
those shapes at a glance; two would hide the bow, and fifty
would bury it in a table nobody reads at the telescope.
Callers who care about a specific region -- the pixels under
H-alpha, say -- name their own positions.

The overlap rule is strict: every reference pixel must lie
inside both solutions' ranges.  Comparing an extrapolated
candidate against the incumbent would measure the cubic's
behaviour where no arc line constrained it, and a drift
report built on extrapolation could block a good solution
or bless a bad one.  Non-overlapping solutions are refused
outright, since there is no pixel where both claims exist.

Mean shift and maximum absolute shift are both reported
because they answer different questions.  The mean says
whether the spectrograph moved; the maximum says whether
any part of the detector moved enough to matter.  The
tolerance applies to the maximum, since a solution that is
fine on average and wrong at the blue end is wrong for the
blue spectra.  Sign is preserved throughout: a candidate
shifted redward and one shifted blueward are different
instrument stories, and absolute values would merge them.

When drift should block activation
---------------------------------
That decision is site policy, and the command deliberately
does not make it.  A shift beyond tolerance exits one so a
script can gate activation on it, but the operator who
knows the spectrograph was refocused, or the grating
reset, may activate anyway with the drift report in the
audit trail.  What the system guarantees is narrower and
more valuable: the comparison was offered, the numbers
were exact, and the decision -- either way -- has a name
and a timestamp attached to it.
"""

from __future__ import annotations

from collections.abc import Sequence
from fractions import Fraction

from astrovault import validation_numbers as numbers
from astrovault import validation_text as text
from astrovault import vocab_spectroscopy as vs
from astrovault import wave_fit
from astrovault.errors import refuse, state
from astrovault.store import Store
from astrovault.wavelength_solutions import active_solution, coefficients_of, get_solution


def _reference_pixels(
    candidate: dict[str, object],
    incumbent: dict[str, object],
    given: Sequence[int] | None,
) -> list[int]:
    low = max(int(str(candidate["pixel_min_milli"])), int(str(incumbent["pixel_min_milli"])))
    high = min(int(str(candidate["pixel_max_milli"])), int(str(incumbent["pixel_max_milli"])))
    if high <= low:
        raise state(
            "solutions_do_not_overlap",
            "the two solutions share no pixel range to compare",
        )
    if given is None:
        return [low + (high - low) * step // 4 for step in range(5)]
    pixels = [
        numbers.require_int(
            pixel, "pixel_milli", minimum=vs.MIN_PIXEL_MILLI, maximum=vs.MAX_PIXEL_MILLI
        )
        for pixel in given
    ]
    if not pixels or len(pixels) > vs.MAX_DRIFT_PIXELS:
        raise refuse(
            "invalid_reference_pixels",
            f"state between 1 and {vs.MAX_DRIFT_PIXELS} reference pixels",
        )
    for pixel in pixels:
        if not low <= pixel <= high:
            raise state(
                "pixel_out_of_range",
                f"reference pixel {numbers.format_milli(pixel)} is outside the overlap "
                f"{numbers.format_milli(low)} to {numbers.format_milli(high)}",
            )
    return pixels


def solution_drift(
    store: Store,
    code: str,
    *,
    against_code: str | None = None,
    reference_pixels_milli: Sequence[int] | None = None,
    tolerance_milli_angstrom: int = vs.DEFAULT_DRIFT_TOLERANCE_MILLI_ANGSTROM,
) -> dict[str, object]:
    """Shift of a candidate solution against the incumbent, per pixel.

    ``ok`` is true while the maximum absolute shift is within
    tolerance; the CLI exits 1 when it is not.
    """
    tolerance = numbers.require_int(
        tolerance_milli_angstrom,
        "tolerance_milli_angstrom",
        minimum=0,
        maximum=vs.MAX_DRIFT_TOLERANCE_MILLI_ANGSTROM,
    )
    candidate = get_solution(store, code)
    if against_code is not None:
        against_code = text.require_code(against_code, "against_code")
        if against_code == candidate["code"]:
            raise refuse("drift_against_self", "a solution cannot drift against itself")
        incumbent = get_solution(store, against_code)
        if (
            incumbent["instrument_code"] != candidate["instrument_code"]
            or incumbent["config_code"] != candidate["config_code"]
        ):
            raise state(
                "drift_setup_mismatch",
                f"solution {against_code} calibrates a different instrument/configuration",
            )
    else:
        if candidate["status"] == "active":
            raise state(
                "drift_against_self",
                f"solution {code} is the active solution; name --against to compare",
            )
        incumbent = active_solution(
            store,
            instrument_code=str(candidate["instrument_code"]),
            config_code=candidate["config_code"],
        )
    pixels = _reference_pixels(candidate, incumbent, reference_pixels_milli)
    candidate_coefficients = coefficients_of(candidate)
    incumbent_coefficients = coefficients_of(incumbent)
    shifts: list[Fraction] = []
    points: list[dict[str, object]] = []
    for pixel in pixels:
        shift = wave_fit.evaluate(candidate_coefficients, pixel) - wave_fit.evaluate(
            incumbent_coefficients, pixel
        )
        shifts.append(shift)
        points.append(
            {
                "pixel_milli": pixel,
                "pixel": numbers.format_milli(pixel),
                "shift_milli_angstrom": numbers.round_half_even_fraction(shift),
                "shift_angstrom": numbers.format_milli(numbers.round_half_even_fraction(shift)),
            }
        )
    max_abs = max(abs(shift) for shift in shifts)
    mean = sum(shifts, Fraction(0)) / len(shifts)
    return {
        "code": candidate["code"],
        "against_code": incumbent["code"],
        "instrument_code": candidate["instrument_code"],
        "config_code": candidate["config_code"],
        "tolerance_milli_angstrom": tolerance,
        "points": points,
        "mean_shift_milli_angstrom": numbers.round_half_even_fraction(mean),
        "max_abs_shift_milli_angstrom": numbers.round_half_even_fraction(max_abs),
        "ok": max_abs <= tolerance,
    }
