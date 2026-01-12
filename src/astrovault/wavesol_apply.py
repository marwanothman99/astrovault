"""Applying and inverting stored wavelength solutions.

Apply refuses pixels outside the fitted range unless
extrapolation is explicitly allowed and flagged; inverse is
exact bisection on the monotonic interval and never
extrapolates. Both report the solution status beside the
answer, so a draft calibration used for a quick look is visibly
a draft in the payload a script consumes.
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
