"""Applying and inverting stored wavelength solutions.

Apply refuses pixels outside the fitted range unless
extrapolation is explicitly allowed and flagged; inverse is
exact bisection on the monotonic interval and never
extrapolates. Both report the solution status beside the
answer, so a draft calibration used for a quick look is visibly
a draft in the payload a script consumes.

Extrapolation policy
--------------------
A polynomial outside its fitted range is an extrapolation of
a curve that was only ever constrained inside it, and cubics
in particular leave the rails quickly.  Apply therefore
refuses out-of-range pixels by default.  The explicit
allowance exists for the legitimate case -- a feature a few
pixels beyond the last arc line, where the operator accepts
the risk knowingly -- and the payload flags the answer so
downstream consumers inherit the warning, not just the
number.

Inverse never extrapolates, even on request.  A wavelength
outside the endpoint range has no pixel under this solution,
and inventing one by extending the curve would report a
detector position where the light demonstrably does not
fall.  The refusal names the endpoint wavelengths so the
operator can see how far outside the request sits.

Both directions report the solution status.  Applying a
draft for a quick look is reasonable work; mistaking its
answer for the active calibration is not, and the status
field is what lets a script refuse drafts while a human
eyeballs them.  The code and status travel with every
answer for that reason.

Precision of the answer
-----------------------
Apply evaluates the exact fraction and rounds once, at
the end, to the milli-angstrom.  Intermediate rounding at
each polynomial term would accumulate error that grows
with degree; a single final rounding bounds the reported
value within half a milli-angstrom of the polynomial's
true value at that pixel.  Inverse reports milli-pixels
with the same discipline.  A round trip -- apply then
inverse -- therefore returns the starting pixel within a
milli-pixel or two at ordinary dispersions, and the tests
pin that bound rather than demanding an identity that
rounding makes impossible.
"""

from __future__ import annotations

from astrovault import validation_numbers as vn
from astrovault import wave_fit
from astrovault.errors import state
from astrovault.spectroscopy_common import parse_pixel, parse_wavelength
from astrovault.store import Store
from astrovault.wavelength_solutions import coefficients_of, get_solution


def apply_solution(
    store: Store,
    code: str,
    *,
    pixel: str | int | None = None,
    pixel_milli: int | None = None,
    allow_extrapolation: bool = False,
) -> dict[str, object]:
    """Wavelength at a pixel position under a stored solution.

    Outside the fitted pixel range the answer is refused unless
    ``allow_extrapolation`` is stated, and then flagged — a
    polynomial outside its arc coverage is a guess, and the
    payload says so.
    """
    solution = get_solution(store, code)
    position = parse_pixel(pixel, pixel_milli)
    extrapolated = not (
        int(solution["pixel_min_milli"]) <= position <= int(solution["pixel_max_milli"])
    )
    if extrapolated and not allow_extrapolation:
        raise state(
            "pixel_out_of_range",
            f"pixel {vn.format_milli(position)} is outside solution {code} range "
            f"{vn.format_milli(int(solution['pixel_min_milli']))} to "
            f"{vn.format_milli(int(solution['pixel_max_milli']))}",
        )
    wavelength = wave_fit.evaluate(coefficients_of(solution), position)
    rounded = vn.round_half_even_fraction(wavelength)
    return {
        "code": solution["code"],
        "status": solution["status"],
        "pixel_milli": position,
        "pixel": vn.format_milli(position),
        "wavelength_milli_angstrom": rounded,
        "wavelength_angstrom": vn.format_milli(rounded),
        "extrapolated": extrapolated,
    }


def inverse_solution(
    store: Store,
    code: str,
    *,
    wavelength_angstrom: str | int | None = None,
    wavelength_milli_angstrom: int | None = None,
) -> dict[str, object]:
    """Pixel position of a wavelength under a stored solution."""
    solution = get_solution(store, code)
    wavelength = parse_wavelength(wavelength_angstrom, wavelength_milli_angstrom)
    position = wave_fit.invert(
        coefficients_of(solution),
        int(solution["pixel_min_milli"]),
        int(solution["pixel_max_milli"]),
        wavelength,
    )
    return {
        "code": solution["code"],
        "status": solution["status"],
        "wavelength_milli_angstrom": wavelength,
        "wavelength_angstrom": vn.format_milli(wavelength),
        "pixel_milli": position,
        "pixel": vn.format_milli(position),
    }
