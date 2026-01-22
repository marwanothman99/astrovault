"""Shared spectroscopy checks: spectrographs, wavelengths, pixels.

Lamps, wavelength solutions, features, and radial velocities all
attach to an instrument that must actually be a spectrograph and
must not be retired; stating that rule once keeps the refusal
codes identical whichever subsystem an operator touches first.
Wavelength and pixel quantities accept decimal text (angstrom,
pixels) or exact integer milli-units, the house exact-unit shape:
both spellings at once is ambiguous and refused, a value finer
than a milli-unit is refused rather than rounded.
"""

from __future__ import annotations

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_spectroscopy as vs
from astrovault.errors import state
from astrovault.store import Row, Store


def require_spectrograph(store: Store, instrument_code: str, takes: str) -> Row:
    """Fetch an instrument and refuse non-spectrographs and retired ones.

    ``takes`` completes the refusal sentence ("it takes no radial
    velocities", "it takes no arc lamps"), so each subsystem keeps
    its own words while the rule and codes stay shared.
    """
    instrument = store.fetch("instruments", instrument_code, "instrument")
    if instrument["kind"] != "spectrograph":
        raise state(
            "instrument_not_spectrograph",
            f"instrument {instrument_code} is a {instrument['kind']}, "
            f"not a spectrograph; it takes no {takes}",
        )
    if instrument["status"] == "retired":
        raise state(
            "instrument_retired",
            f"instrument {instrument_code} is retired; it takes no {takes}",
        )
    return instrument


def parse_wavelength(
    angstrom: str | int | None,
    milli_angstrom: int | None,
    field: str = "wavelength_angstrom",
    *,
    default: int | None = None,
) -> int:
    """One wavelength as decimal angstrom or integer milli-angstrom."""
    return vn.parse_exact_bounded(
        angstrom,
        milli_angstrom,
        vn.parse_decimal_milli,
        field,
        minimum=vs.MIN_WAVELENGTH_MILLI_ANGSTROM,
        maximum=vs.MAX_WAVELENGTH_MILLI_ANGSTROM,
        default=default,
    )


def optional_wavelength(
    angstrom: str | int | None,
    milli_angstrom: int | None,
    field: str = "wavelength_angstrom",
) -> int | None:
    """An optional wavelength; neither spelling means not given."""
    if angstrom is None and milli_angstrom is None:
        return None
    return parse_wavelength(angstrom, milli_angstrom, field)


def parse_pixel(
    pixels: str | int | None,
    pixel_milli: int | None,
    field: str = "pixel",
    *,
    default: int | None = None,
) -> int:
    """One pixel position as decimal pixels or integer milli-pixels."""
    return vn.parse_exact_bounded(
        pixels,
        pixel_milli,
        vn.parse_decimal_milli,
        field,
        minimum=vs.MIN_PIXEL_MILLI,
        maximum=vs.MAX_PIXEL_MILLI,
        default=default,
    )


def wavelength_window(minimum: int | None, maximum: int | None) -> tuple[int | None, int | None]:
    """Validate an inclusive milli-angstrom list window."""
    return (
        vn.optional_int(
            minimum,
            "min_wavelength_milli_angstrom",
            minimum=vs.MIN_WAVELENGTH_MILLI_ANGSTROM,
            maximum=vs.MAX_WAVELENGTH_MILLI_ANGSTROM,
        ),
        vn.optional_int(
            maximum,
            "max_wavelength_milli_angstrom",
            minimum=vs.MIN_WAVELENGTH_MILLI_ANGSTROM,
            maximum=vs.MAX_WAVELENGTH_MILLI_ANGSTROM,
        ),
    )


def fetch_optional_parent(
    store: Store, code: str | None, field: str, table: str, label: str
) -> str | None:
    """Validate an optional parent filter and require it to exist.

    A named target/product/instrument filter that does not exist
    is not-found, never an empty list that looks like a quiet
    spectrum; an absent filter stays absent.
    """
    validated = vt.optional_code(code, field)
    if validated is not None:
        store.fetch(table, validated, label)
    return validated
