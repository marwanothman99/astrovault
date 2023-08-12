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
from decimal import ROUND_HALF_EVEN, Decimal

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
