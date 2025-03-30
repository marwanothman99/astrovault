"""Sexagesimal sky coordinates, parsed and formatted exactly.

Right ascension is ``HH:MM:SS.ss`` (hours of time, 15 degrees per hour);
declination is ``[+-]DD:MM:SS.s`` where the sign applies to the whole
angle, so ``-00:30:00`` is half a degree south, not north. Components are
combined with :class:`~decimal.Decimal`, never binary float addition, and
out-of-range components (minutes of 60, an RA hour of 24, a declination
past the pole) are refused rather than normalised.
"""

from __future__ import annotations

import re
from collections.abc import MutableMapping
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from typing import Any

from astrovault.errors import ValidationError

_RA_RE = re.compile(r"^(\d{1,2}):([0-5]\d):([0-5]\d(?:\.\d+)?)$")
_DEC_RE = re.compile(r"^([+-]?)(\d{1,2}):([0-5]\d):([0-5]\d(?:\.\d+)?)$")


def _invalid(field: str, text: str, shape: str) -> ValidationError:
    return ValidationError(
        f"{field} must be sexagesimal {shape}: {text!r}", code="invalid_sexagesimal"
    )


def parse_ra_sexagesimal(value: str, field: str = "ra") -> float:
    """Parse ``HH:MM:SS.ss`` right ascension into degrees in [0, 360)."""
    text = value.strip() if isinstance(value, str) else ""
    match = _RA_RE.match(text)
    if match is None:
        raise _invalid(field, text, "HH:MM:SS.ss")
    hours, minutes, seconds = int(match[1]), int(match[2]), Decimal(match[3])
    if hours > 23:
        raise _invalid(field, text, "HH:MM:SS.ss with HH in 00-23")
    degrees = (Decimal(hours) + Decimal(minutes) / 60 + seconds / 3600) * 15
    return float(degrees)


def parse_dec_sexagesimal(value: str, field: str = "dec") -> float:
    """Parse ``[+-]DD:MM:SS.s`` declination into degrees in [-90, 90]."""
    text = value.strip() if isinstance(value, str) else ""
    match = _DEC_RE.match(text)
    if match is None:
        raise _invalid(field, text, "[+-]DD:MM:SS.s")
    sign = Decimal(-1) if match[1] == "-" else Decimal(1)
    degrees_part, minutes, seconds = int(match[2]), int(match[3]), Decimal(match[4])
    if degrees_part > 90 or (degrees_part == 90 and (minutes or seconds)):
        raise _invalid(field, text, "[+-]DD:MM:SS.s within the poles")
    degrees = Decimal(degrees_part) + Decimal(minutes) / 60 + seconds / 3600
    return float(sign * degrees)


def format_ra_sexagesimal(ra_deg: float) -> str:
    """Format degrees as ``HH:MM:SS.ss``, rounding half-even to centiseconds."""
    centiseconds = int(
        (Decimal(str(ra_deg)) / 15 * 360000).quantize(Decimal(1), rounding=ROUND_HALF_EVEN)
    ) % (24 * 360000)
    hours, remainder = divmod(centiseconds, 360000)
    minutes, remainder = divmod(remainder, 6000)
    seconds, hundredths = divmod(remainder, 100)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{hundredths:02d}"


def format_dec_sexagesimal(dec_deg: float) -> str:
    """Format degrees as ``[+-]DD:MM:SS.s``, rounding half-even to deciseconds."""
    deciseconds = int(
        (Decimal(str(abs(dec_deg))) * 36000).quantize(Decimal(1), rounding=ROUND_HALF_EVEN)
    )
    deciseconds = min(deciseconds, 90 * 36000)
    degrees, remainder = divmod(deciseconds, 36000)
    minutes, remainder = divmod(remainder, 600)
    seconds, tenths = divmod(remainder, 10)
    sign = "-" if dec_deg < 0 else "+"
    return f"{sign}{degrees:02d}:{minutes:02d}:{seconds:02d}.{tenths}"


# --- Exact integer micro-arcseconds (survey fields, transients) ---
#
# One degree is 3,600,000,000 micro-arcseconds, so decimal-degree text
# with up to eight fractional digits and sexagesimal text (RA
# centiseconds of time = 150,000 micro-arcseconds, Dec deciseconds =
# 100,000) both convert exactly into integers. Storage and comparison
# therefore never involve binary floats, unlike the legacy float-degree
# target catalogue above. Display degrees are rounded half-even to six
# places; the stored integer is the truth.

MICROARCSEC_PER_DEGREE = 3_600_000_000
RA_MICROARCSEC_MAX = 360 * MICROARCSEC_PER_DEGREE - 1
DEC_MICROARCSEC_MAX = 90 * MICROARCSEC_PER_DEGREE


def _sexagesimal_parts(
    value: str, field: str, pattern: re.Pattern[str], shape: str
) -> re.Match[str]:
    text = value.strip() if isinstance(value, str) else ""
    match = pattern.match(text)
    if match is None:
        raise _invalid(field, text, shape)
    return match


def parse_ra_microarcsec(value: str, field: str = "ra") -> int:
    """Parse ``HH:MM:SS.ss`` RA into exact integer micro-arcseconds."""
    match = _sexagesimal_parts(value, field, _RA_RE, "HH:MM:SS.ss")
    hours, minutes, seconds = int(match[1]), int(match[2]), Decimal(match[3])
    if hours > 23:
        raise _invalid(field, value.strip(), "HH:MM:SS.ss with HH in 00-23")
    microarcsec = (Decimal(hours * 3600 + minutes * 60) + seconds) * 15_000_000
    if microarcsec != microarcsec.to_integral_value():
        raise _invalid(field, value.strip(), "HH:MM:SS.ss to centiseconds")
    return int(microarcsec)


def parse_dec_microarcsec(value: str, field: str = "dec") -> int:
    """Parse ``[+-]DD:MM:SS.s`` Dec into exact integer micro-arcseconds."""
    match = _sexagesimal_parts(value, field, _DEC_RE, "[+-]DD:MM:SS.s")
    sign = -1 if match[1] == "-" else 1
    degrees, minutes, seconds = int(match[2]), int(match[3]), Decimal(match[4])
    if degrees > 90 or (degrees == 90 and (minutes or seconds)):
        raise _invalid(field, value.strip(), "[+-]DD:MM:SS.s within the poles")
    microarcsec = (Decimal(degrees * 3600 + minutes * 60) + seconds) * 1_000_000
    if microarcsec != microarcsec.to_integral_value():
        raise _invalid(field, value.strip(), "[+-]DD:MM:SS.s to microseconds of arc")
    return sign * int(microarcsec)


def parse_degrees_microarcsec(value: str | int | None, field: str) -> int:
    """Parse decimal-degree text exactly into integer micro-arcseconds.

    Binary floats are refused (they cannot spell most decimals);
    anything finer than one micro-arcsecond is refused, not rounded.
    """
    if isinstance(value, bool) or value is None or isinstance(value, float):
        raise ValidationError(
            f"{field} must be given as decimal text, not {type(value).__name__}",
            code="invalid_decimal",
        )
    try:
        degrees = Decimal(value) if isinstance(value, int) else Decimal(value.strip())
    except InvalidOperation:
        # Only a malformed decimal is a validation refusal; a programming
        # error (a non-text, non-int value reaching here) propagates.
        raise ValidationError(
            f"{field} is not a valid decimal number: {value!r}", code="invalid_decimal"
        ) from None
    if not degrees.is_finite():
        raise ValidationError(f"{field} must be finite: {value!r}", code="invalid_decimal")
    microarcsec = degrees * MICROARCSEC_PER_DEGREE
    if microarcsec != microarcsec.to_integral_value():
        raise ValidationError(
            f"{field} is not a whole number of micro-arcseconds: {value!r}",
            code="fractional_microarcsec",
        )
    return int(microarcsec)


def _round_half_even_div(numerator: int, denominator: int) -> int:
    quotient, remainder = divmod(abs(numerator), denominator)
    if 2 * remainder > denominator or (2 * remainder == denominator and quotient % 2 == 1):
        quotient += 1
    return -quotient if numerator < 0 else quotient


def format_ra_microarcsec(microarcsec: int) -> str:
    """Format RA micro-arcseconds as ``HH:MM:SS.ss`` (half-even centiseconds)."""
    centiseconds = _round_half_even_div(microarcsec, 150_000) % (24 * 360_000)
    hours, remainder = divmod(centiseconds, 360_000)
    minutes, remainder = divmod(remainder, 6_000)
    seconds, hundredths = divmod(remainder, 100)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}.{hundredths:02d}"


def format_dec_microarcsec(microarcsec: int) -> str:
    """Format Dec micro-arcseconds as ``[+-]DD:MM:SS.s`` (half-even deciseconds)."""
    deciseconds = min(_round_half_even_div(abs(microarcsec), 100_000), 90 * 36_000)
    degrees, remainder = divmod(deciseconds, 36_000)
    minutes, remainder = divmod(remainder, 600)
    seconds, tenths = divmod(remainder, 10)
    sign = "-" if microarcsec < 0 else "+"
    return f"{sign}{degrees:02d}:{minutes:02d}:{seconds:02d}.{tenths}"


def format_degrees_microarcsec(microarcsec: int) -> str:
    """Display degrees for a micro-arcsecond value, half-even to 6 places."""
    microdegrees = _round_half_even_div(microarcsec, 3_600)
    sign = "-" if microdegrees < 0 else ""
    whole, remainder = divmod(abs(microdegrees), 1_000_000)
    if remainder == 0:
        return f"{sign}{whole}"
    return f"{sign}{whole}.{remainder:06d}".rstrip("0")


def resolve_axis_microarcsec(
    degrees: str | int | None,
    sexagesimal: str | None,
    microarcsec: int | None,
    *,
    field: str,
    sexagesimal_parser: object,
    minimum: int,
    maximum: int,
) -> int:
    """One sky axis from exactly one spelling, range-checked exactly.

    Decimal-degree text, sexagesimal text, or integer micro-arcseconds:
    giving two spellings is ambiguous and giving none is incomplete;
    both are refused rather than guessed. Shared by survey fields and
    transient events so the two exact-coordinate domains cannot drift.
    """
    given = [value is not None for value in (degrees, sexagesimal, microarcsec)]
    if sum(given) != 1:
        raise ValidationError(
            f"give exactly one of {field}_deg, {field} sexagesimal, or {field}_microarcsec",
            code="ambiguous_coordinate" if any(given) else "coordinate_required",
        )
    if microarcsec is not None:
        if isinstance(microarcsec, bool) or not isinstance(microarcsec, int):
            raise ValidationError(f"{field}_microarcsec must be an integer", code="invalid_integer")
        value = microarcsec
    elif sexagesimal is not None:
        value = sexagesimal_parser(sexagesimal, field)  # type: ignore[operator]
    else:
        value = parse_degrees_microarcsec(degrees, f"{field}_deg")
    if value < minimum or value > maximum:
        raise ValidationError(
            f"{field} must be between {minimum} and {maximum} micro-arcseconds: {value}",
            code="out_of_range",
        )
    return value


def enrich_sky_position(row: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
    """Attach display RA/Dec (degrees text + sexagesimal) to a stored row."""
    ra = int(row["ra_microarcsec"])
    dec = int(row["dec_microarcsec"])
    row["ra_deg"] = format_degrees_microarcsec(ra)
    row["dec_deg"] = format_degrees_microarcsec(dec)
    row["ra_sexagesimal"] = format_ra_microarcsec(ra)
    row["dec_sexagesimal"] = format_dec_microarcsec(dec)
    return row


@dataclass(frozen=True)
class SkyPosition:
    """One sky position in any spelling, per axis exactly one of them.

    Decimal-degree text, sexagesimal text, or integer micro-arcseconds
    for each axis; resolution refuses ambiguous or missing spellings.
    Survey fields and transient events both take this value object, so
    the exact-coordinate contract has one declaration.
    """

    ra_deg: str | int | None = None
    dec_deg: str | int | None = None
    ra_sexagesimal: str | None = None
    dec_sexagesimal: str | None = None
    ra_microarcsec: int | None = None
    dec_microarcsec: int | None = None


def resolve_sky_position(position: SkyPosition) -> dict[str, int]:
    """Both axes of ``position`` as storage-ready micro-arcseconds."""
    return {
        "ra_microarcsec": resolve_axis_microarcsec(
            position.ra_deg,
            position.ra_sexagesimal,
            position.ra_microarcsec,
            field="ra",
            sexagesimal_parser=parse_ra_microarcsec,
            minimum=0,
            maximum=RA_MICROARCSEC_MAX,
        ),
        "dec_microarcsec": resolve_axis_microarcsec(
            position.dec_deg,
            position.dec_sexagesimal,
            position.dec_microarcsec,
            field="dec",
            sexagesimal_parser=parse_dec_microarcsec,
            minimum=-DEC_MICROARCSEC_MAX,
            maximum=DEC_MICROARCSEC_MAX,
        ),
    }
