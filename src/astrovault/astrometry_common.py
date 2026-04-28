"""Shared astrometry checks: exact units, nominal offsets, instruments.

Every astrometry creator states its quantities the house way --
decimal text or exact integer units, both spellings at once
refused, a value finer than the stored unit refused rather than
rounded. Epochs are decimal years stored as micro-years, plate
scale/RMS/uncertainty/radius/parallax are arcseconds stored as
milli-arcseconds, rotation is degrees stored as milli-degrees,
pixels are stored as milli-pixels, and offsets are arcseconds
stored as micro-arcseconds. Stating the parsers once keeps the
refusal codes identical across solutions, measurements, fits,
and cross-matching.

Nominal position and offsets
----------------------------
A target's catalogue position is legacy float degrees (see
``targets``); converting it to micro-arcseconds rounds half-even
through its decimal spelling, and that integer is the nominal
position offsets are measured from. The conversion is stated in
payloads wherever it matters, because an offset series is only
as absolute as the nominal it hangs from -- differential
astrometry has always had this property, and the payload says
so rather than hiding it behind six decimal places.

The east offset is ``delta-alpha * cos(dec)`` evaluated at the
nominal declination, wrapped through RA 0h so a target at
23h59m measured just past midnight gets a small positive offset,
not a near-full-circle negative one. Near the pole the cosine
collapses and an east offset stops meaning anything; converting
offsets back to an absolute position refuses within a tenth of
a degree of either pole, where the honest spelling is the
absolute position itself.

Instruments that take positions
-------------------------------
An imager, coronagraph, interferometer, or radio receiver
measures positions; a photometer or spectrograph does not, and
a retired instrument measures nothing new. Catalogue positions
cite no instrument at all -- forcing a Gaia row to name a local
camera would be provenance theatre. The gate is the shared
instrument-kind helper, so the retired refusal code matches
photometry and spectroscopy exactly.

Rounding at the boundary
------------------------
Float trigonometry (the cosine above, projections, separations)
rounds half-even to whole micro-arcseconds when it lands in a
payload or a stored integer. Half-even is the house rule: ties
go to the even neighbour so repeated conversions do not drift
systematically east or north.
"""

from __future__ import annotations

import math
from decimal import ROUND_HALF_EVEN, Decimal
from fractions import Fraction
from typing import TypedDict

from astrovault import validation_numbers as vn
from astrovault import vocab_astrometry as va
from astrovault.coordinates import (
    DEC_MICROARCSEC_MAX,
    MICROARCSEC_PER_DEGREE,
    SkyPosition,
    format_dec_microarcsec,
    format_degrees_microarcsec,
    format_ra_microarcsec,
    resolve_sky_position,
)
from astrovault.errors import refuse
from astrovault.instruments import require_instrument_kind
from astrovault.store import Row, Store

FULL_CIRCLE_MICROARCSEC = 360 * MICROARCSEC_PER_DEGREE
POSITION_INSTRUMENT_KINDS = ("imager", "coronagraph", "interferometer", "radio-receiver")
# Within this declination of a pole, east offsets are refused.
POLE_GUARD_MICROARCSEC = MICROARCSEC_PER_DEGREE // 10


class PositionSpellings(TypedDict, total=False):
    """The three sky-position spellings, as keyword arguments."""

    ra_deg: str | int | None
    dec_deg: str | int | None
    ra_sexagesimal: str | None
    dec_sexagesimal: str | None
    ra_microarcsec: int | None
    dec_microarcsec: int | None


def resolve_spellings(spellings: PositionSpellings) -> tuple[int, int]:
    """Absolute (RA, Dec) micro-arcseconds from one spelling set."""
    resolved = resolve_sky_position(SkyPosition(**spellings))
    return resolved["ra_microarcsec"], resolved["dec_microarcsec"]


def series_head(
    target_code: str, target: Row, rows: list[Row], reference: int
) -> dict[str, object]:
    """Shared fit-report head: target, nominal, span, reference epoch."""
    nominal_ra, nominal_dec = nominal_microarcsec(target)
    return {
        "target": target_code,
        "nominal": sky_payload(nominal_ra, nominal_dec),
        "measurements": len(rows),
        "epoch_first": rows[0]["epoch"],
        "epoch_last": rows[-1]["epoch"],
        "reference_epoch": vn.format_micro(reference),
    }


def require_position_instrument(store: Store, instrument_code: str) -> Row:
    """Fetch an instrument that measures positions, refusing retired ones."""
    return require_instrument_kind(
        store,
        instrument_code,
        POSITION_INSTRUMENT_KINDS,
        refusal_code="instrument_not_astrometry",
        kind_words="an imager, coronagraph, interferometer, or radio receiver",
        takes="position measurements",
    )


def parse_epoch(epoch: str | int | None, epoch_micro_year: int | None) -> int:
    """One decimal epoch year as text or integer micro-years."""
    return vn.parse_exact_bounded(
        epoch,
        epoch_micro_year,
        vn.parse_decimal_micro,
        "epoch",
        minimum=va.MIN_EPOCH_MICRO_YEAR,
        maximum=va.MAX_EPOCH_MICRO_YEAR,
    )


def optional_epoch(epoch: str | int | None, epoch_micro_year: int | None) -> int | None:
    """An optional epoch; neither spelling means not given."""
    if epoch is None and epoch_micro_year is None:
        return None
    return parse_epoch(epoch, epoch_micro_year)


def _milli_arcsec(
    text: str | int | None, exact: int | None, field: str, minimum: int, maximum: int
) -> int:
    return vn.parse_exact_bounded(
        text, exact, vn.parse_decimal_milli, field, minimum=minimum, maximum=maximum
    )


def parse_plate_scale(text: str | int | None, exact: int | None) -> int:
    """Plate scale in arcseconds per pixel, stored milli-arcseconds."""
    return _milli_arcsec(
        text,
        exact,
        "plate_scale",
        va.MIN_PLATE_SCALE_MILLI_ARCSEC,
        va.MAX_PLATE_SCALE_MILLI_ARCSEC,
    )


def parse_rms(text: str | int | None, exact: int | None) -> int:
    """Solution RMS in arcseconds, stored milli-arcseconds."""
    return _milli_arcsec(text, exact, "rms", va.MIN_RMS_MILLI_ARCSEC, va.MAX_RMS_MILLI_ARCSEC)


def parse_uncertainty_mas(text: str | int | None, exact: int | None) -> int:
    """Positional uncertainty in arcseconds, stored milli-arcseconds."""
    return _milli_arcsec(
        text,
        exact,
        "uncertainty",
        va.MIN_UNCERTAINTY_MILLI_ARCSEC,
        va.MAX_UNCERTAINTY_MILLI_ARCSEC,
    )


def parse_radius_mas(text: str | int | None, exact: int | None) -> int:
    """Cross-match radius in arcseconds, stored milli-arcseconds."""
    return _milli_arcsec(
        text, exact, "radius", va.MIN_RADIUS_MILLI_ARCSEC, va.MAX_RADIUS_MILLI_ARCSEC
    )


def parse_parallax_mas(text: str | int | None, exact: int | None) -> int:
    """Parallax in arcseconds, stored milli-arcseconds; positive only."""
    return _milli_arcsec(
        text, exact, "parallax", va.MIN_PARALLAX_MILLI_ARCSEC, va.MAX_PARALLAX_MILLI_ARCSEC
    )


def parse_rotation(text: str | int | None, exact: int | None) -> int:
    """Rotation in degrees, stored milli-degrees in (-180, 180]."""
    return _milli_arcsec(
        text, exact, "rotation", va.MIN_ROTATION_MILLI_DEG, va.MAX_ROTATION_MILLI_DEG
    )


def parse_pixel(text: str | int | None, exact: int | None, field: str) -> int:
    """One pixel coordinate as decimal text or integer milli-pixels."""
    return _milli_arcsec(
        text, exact, field, -va.MAX_REFERENCE_PIXEL_MILLI, va.MAX_REFERENCE_PIXEL_MILLI
    )


def parse_offset(text: str | int | None, exact: int | None, field: str) -> int:
    """One sky offset in arcseconds, stored micro-arcseconds."""
    return vn.parse_exact_bounded(
        text,
        exact,
        vn.parse_decimal_micro,
        field,
        minimum=-va.MAX_OFFSET_MICROARCSEC,
        maximum=va.MAX_OFFSET_MICROARCSEC,
    )


def round_half_even_float(value: float) -> int:
    """A float quantity rounded half-even to a whole stored unit."""
    return int(Decimal(str(value)).quantize(Decimal(1), rounding=ROUND_HALF_EVEN))


def nominal_microarcsec(target: Row) -> tuple[int, int]:
    """A target's catalogue position as integer micro-arcseconds.

    The catalogue stores float degrees; the decimal spelling of
    that float, scaled exactly and rounded half-even, is the
    nominal position every offset in this subsystem hangs from.
    """
    ra = round_half_even_float(float(target["ra_deg"]) * MICROARCSEC_PER_DEGREE)
    dec = round_half_even_float(float(target["dec_deg"]) * MICROARCSEC_PER_DEGREE)
    return ra % FULL_CIRCLE_MICROARCSEC, dec


def wrap_ra_microarcsec(value: int) -> int:
    """Wrap an RA micro-arcsecond value into [0, 360 degrees)."""
    return value % FULL_CIRCLE_MICROARCSEC


def ra_delta_microarcsec(ra: int, nominal_ra: int) -> int:
    """Signed smallest RA difference, wrapped through 0h."""
    half = FULL_CIRCLE_MICROARCSEC // 2
    return (ra - nominal_ra + half) % FULL_CIRCLE_MICROARCSEC - half


def offsets_from_absolute(
    nominal: tuple[int, int], ra_microarcsec: int, dec_microarcsec: int
) -> tuple[int, int]:
    """East/north offsets of an absolute position from the nominal.

    East is ``delta-alpha * cos(nominal dec)`` -- the arc on the
    sky, not raw delta-alpha -- rounded half-even to whole
    micro-arcseconds; north is the plain declination difference.
    """
    nominal_ra, nominal_dec = nominal
    cosine = math.cos(math.radians(nominal_dec / MICROARCSEC_PER_DEGREE))
    east = round_half_even_float(ra_delta_microarcsec(ra_microarcsec, nominal_ra) * cosine)
    return east, dec_microarcsec - nominal_dec


def absolute_from_offsets(
    nominal: tuple[int, int], east_microarcsec: int, north_microarcsec: int
) -> tuple[int, int]:
    """Absolute position from east/north offsets about the nominal.

    Refused within a tenth of a degree of a pole, where dividing
    by the collapsing cosine would manufacture RA precision the
    offset never carried.
    """
    nominal_ra, nominal_dec = nominal
    if abs(nominal_dec) > DEC_MICROARCSEC_MAX - POLE_GUARD_MICROARCSEC:
        raise refuse(
            "offset_at_pole",
            "east offsets are meaningless within 0.1 deg of a pole; "
            "give the absolute position instead",
        )
    dec = nominal_dec + north_microarcsec
    if dec < -DEC_MICROARCSEC_MAX or dec > DEC_MICROARCSEC_MAX:
        raise refuse("out_of_range", f"declination past the pole: {dec} micro-arcseconds")
    cosine = math.cos(math.radians(nominal_dec / MICROARCSEC_PER_DEGREE))
    ra = nominal_ra + round_half_even_float(east_microarcsec / cosine)
    return wrap_ra_microarcsec(ra), dec


def enrich_sky(row: Row, prefix: str = "") -> Row:
    """Display spellings beside stored ``<prefix>ra/dec_microarcsec``."""
    ra = int(row[f"{prefix}ra_microarcsec"])
    dec = int(row[f"{prefix}dec_microarcsec"])
    row[f"{prefix}ra_deg"] = format_degrees_microarcsec(ra)
    row[f"{prefix}dec_deg"] = format_degrees_microarcsec(dec)
    row[f"{prefix}ra_sexagesimal"] = format_ra_microarcsec(ra)
    row[f"{prefix}dec_sexagesimal"] = format_dec_microarcsec(dec)
    return row


def sky_payload(ra_microarcsec: int, dec_microarcsec: int) -> dict[str, object]:
    """One sky position in every spelling a payload reports."""
    return enrich_sky({"ra_microarcsec": ra_microarcsec, "dec_microarcsec": dec_microarcsec})


def fraction_text(value: Fraction) -> str:
    """An exact rational as ``numerator/denominator`` (or a whole)."""
    if value.denominator == 1:
        return str(value.numerator)
    return f"{value.numerator}/{value.denominator}"
