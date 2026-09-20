"""Numeric validation: exact integers, decimal text, and money.

Money is integer USD cents parsed exactly with
:class:`~decimal.Decimal` so fractional cents are refused; binary
floats are refused wherever an exact quantity is required. See
``validation_text`` for text/identity and ``validation_dates`` for
dates and times.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from decimal import Decimal, InvalidOperation
from fractions import Fraction

from astrovault.errors import refuse
from astrovault.validation_text import require_actor, require_text


def require_int(value: int | None, field: str, *, minimum: int, maximum: int) -> int:
    if value is None or isinstance(value, bool) or not isinstance(value, int):
        raise refuse("invalid_integer", f"{field} must be an integer")
    if value < minimum or value > maximum:
        raise refuse("out_of_range", f"{field} must be between {minimum} and {maximum}: {value}")
    return value


MAX_ID = 10**12


def optional_int(value: int | None, field: str, *, minimum: int, maximum: int) -> int | None:
    """Validate an optional bounded integer filter; None stays None."""
    if value is None:
        return None
    return require_int(value, field, minimum=minimum, maximum=maximum)


def require_id(value: int | None, field: str) -> int:
    """Validate a positive row id, bounded so it stays a sane SQLite key."""
    return require_int(value, field, minimum=1, maximum=MAX_ID)


def require_actor_id(actor: str | None, value: int | None, field: str) -> tuple[str, int]:
    """Actor plus a required row id, validated in one statement."""
    return require_actor(actor), require_id(value, field)


def optional_id(value: int | None, field: str) -> int | None:
    """Optional-id twin of :func:`require_id`; ``None`` stays None."""
    return optional_int(value, field, minimum=1, maximum=MAX_ID)


def require_float(value: float | None, field: str, *, minimum: float, maximum: float) -> float:
    if value is None or isinstance(value, bool) or not isinstance(value, int | float):
        raise refuse("invalid_number", f"{field} must be a number")
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        raise refuse("invalid_number", f"{field} must be finite")
    if number < minimum or number > maximum:
        raise refuse("out_of_range", f"{field} must be between {minimum} and {maximum}: {number}")
    return number


def _decimal(value: str | int | None, field: str, code: str) -> Decimal:
    """Exact decimal from text/int; binary floats are refused outright."""
    if isinstance(value, bool) or value is None or isinstance(value, float):
        raise refuse(code, f"{field} must be given as decimal text, not {type(value).__name__}")
    if isinstance(value, int):
        return Decimal(value)
    text = require_text(value, field, max_length=32)
    try:
        number = Decimal(text)
    except InvalidOperation:
        raise refuse(code, f"{field} is not a valid decimal number: {text!r}") from None
    if not number.is_finite():
        raise refuse(code, f"{field} must be finite: {text!r}")
    return number


def _scaled(
    value: str | int | None, field: str, factor: int, invalid: str, code: str, fraction: str
) -> int:
    scaled = _decimal(value, field, invalid) * factor
    if scaled != scaled.to_integral_value():
        raise refuse(code, f"{field} {fraction}: {value!r}")
    return int(scaled)


def resolve_exact_unit(
    text: str | int | None,
    exact: int | None,
    parser: Callable[[str | int | None, str], int],
    field: str,
    *,
    default: int | None = None,
) -> int:
    """One exact quantity given as decimal text or as integer units.

    Creators accept both spellings (``--hours 1.5`` on the CLI, integer
    minutes from import, where 1 minute has no exact decimal-hours form).
    Giving both is ambiguous and refused; giving neither falls back to
    ``default`` when the creator has one.
    """
    if text is not None and exact is not None:
        raise refuse(
            "ambiguous_quantity", f"give only one of {field} as decimal text or exact integer units"
        )
    if exact is not None:
        return require_int(exact, field, minimum=-(10**18), maximum=10**18)
    if text is not None:
        return parser(text, field)
    if default is not None:
        return default
    raise refuse("blank_field", f"{field} is required")


def parse_exact_bounded(
    text: str | int | None,
    exact: int | None,
    parser: Callable[[str | int | None, str], int],
    field: str,
    *,
    minimum: int,
    maximum: int,
    default: int | None = None,
) -> int:
    """One exact quantity (decimal text or integer units), range-checked.

    The shared shape behind telemetry milli-values, pointing
    micro-degrees, and detector milli/micro figures: both spellings
    given is ambiguous, neither falls back to ``default`` or refuses.
    """
    value = resolve_exact_unit(text, exact, parser, field, default=default)
    return require_int(value, field, minimum=minimum, maximum=maximum)


def optional_milli_bounded(
    text: str | int | None,
    exact: int | None,
    field: str,
    minimum: int,
    maximum: int,
) -> int | None:
    """One optional milli-unit quantity; neither spelling is absent."""
    if text is None and exact is None:
        return None
    return parse_exact_bounded(
        text, exact, parse_decimal_milli, field, minimum=minimum, maximum=maximum
    )


def parse_percent_bps(value: str | int | None, field: str) -> int:
    """Percent decimal text as exact basis points (parser for bounded)."""
    milli_percent = parse_decimal_milli(value, field)
    if milli_percent % 10:
        raise refuse("fractional_bps", f"{field} is not a whole number of basis points: {value!r}")
    return milli_percent // 10


def spelling_text(inputs: Mapping[str, object], name: str) -> str | int | None:
    """One decimal-text spelling from a declared field set, or refuse."""
    value = inputs.get(name)
    if value is not None and not isinstance(value, str | int):
        raise refuse("invalid_decimal", f"{name} must be decimal text")
    return value


def spelling_exact(inputs: Mapping[str, object], name: str) -> int | None:
    """One exact-integer spelling from a declared field set, or refuse."""
    value = inputs.get(name)
    if value is not None and (isinstance(value, bool) or not isinstance(value, int)):
        raise refuse("invalid_integer", f"{name} must be an integer")
    return value


def parse_money_cents(value: str | int | None, field: str = "amount") -> int:
    """Parse a USD amount exactly into integer cents; refuse fractions of a cent."""
    cents = _decimal(value, field, "invalid_amount") * 100
    if cents != cents.to_integral_value():
        raise refuse("fractional_cents", f"{field} has a fraction of a cent: {value!r}")
    return int(cents)


def parse_hours_to_minutes(value: str | int | None, field: str = "hours") -> int:
    """Parse decimal hours exactly into whole minutes.

    Time is stored and compared as integer minutes everywhere; a value that
    is not a whole number of minutes (``0.01`` hours) is refused rather than
    rounded, and binary floats are refused outright because they cannot
    represent most decimal hours exactly.
    """
    return _scaled(
        value, field, 60, "invalid_hours", "fractional_minutes", "is not a whole number of minutes"
    )


def parse_seconds_to_milliseconds(value: str | int | None, field: str = "seconds") -> int:
    """Parse decimal seconds exactly into integer milliseconds.

    Calibration exposure times are stored as integer milliseconds, so
    ``0.5`` seconds is 500 and ``0.0001`` is refused, never rounded.
    """
    return _scaled(
        value,
        field,
        1000,
        "invalid_seconds",
        "fractional_milliseconds",
        "is not a whole number of milliseconds",
    )


def _decimal_parser(
    factor: int, code: str, fraction: str
) -> Callable[[str | int | None, str], int]:
    def parse(value: str | int | None, field: str) -> int:
        return _scaled(value, field, factor, "invalid_decimal", code, fraction)

    return parse


# Exact decimal parsers by scale: seeing/airmass milli-units,
# environmental tenths, pointing/detector micro-units. A value finer
# than the scale is refused, never rounded; binary floats refuse too.
parse_decimal_milli = _decimal_parser(
    1000, "fractional_milli", "is not a whole number of thousandths"
)


parse_decimal_tenths = _decimal_parser(10, "fractional_tenths", "is not a whole number of tenths")


parse_decimal_micro = _decimal_parser(
    1_000_000, "fractional_micro", "is not a whole number of millionths"
)


def _format_scaled(value: int, factor: int, digits: int) -> str:
    sign = "-" if value < 0 else ""
    whole, remainder = divmod(abs(value), factor)
    if remainder == 0:
        return f"{sign}{whole}"
    return f"{sign}{whole}.{remainder:0{digits}d}".rstrip("0")


def format_micro(value: int) -> str:
    """Format integer millionths as trimmed decimal text (1500 -> '0.0015')."""
    return _format_scaled(value, 1_000_000, 6)


def format_tenths(value: int) -> str:
    """Format integer tenths as trimmed decimal text (125 -> '12.5', -30 -> '-3')."""
    return _format_scaled(value, 10, 1)


def format_milli(value: int) -> str:
    """Format integer thousandths as trimmed decimal text (1250 -> '1.25')."""
    return _format_scaled(value, 1000, 3)


def round_half_even_div(numerator: int, denominator: int) -> int:
    """``numerator / denominator`` rounded half-even, exact integer arithmetic.

    The one rounding rule for money that must land on whole cents: hourly
    rates applied to minutes, and tax basis points applied to a subtotal.
    Ties go to the even neighbour so repeated charges do not drift upward.
    """
    sign = -1 if numerator < 0 else 1
    quotient, remainder = divmod(abs(numerator), denominator)
    if 2 * remainder > denominator or (2 * remainder == denominator and quotient % 2 == 1):
        quotient += 1
    return sign * quotient


def round_half_even_fraction(value: Fraction) -> int:
    """An exact rational rounded half-even to an integer.

    The Fraction twin of :func:`round_half_even_div`, for fits and
    ratios that already carry their exact value as a Fraction
    (wavelength polynomials, redshift medians, Doppler shifts).
    """
    return round_half_even_div(value.numerator, value.denominator)


def estimated_cost_cents(minutes: int, hourly_rate_cents: int) -> int:
    """Exact cost of ``minutes`` at an hourly rate, round-half-even to cents."""
    return round_half_even_div(minutes * hourly_rate_cents, 60)


def share_bps(part: int, total: int) -> int:
    """``part / total`` in floored basis points; 0 when ``total`` is 0.

    Floored, never rounded: a share must not round up into a threshold
    it has not reached (two of three is 6666 bps, not 6667), which is
    the rule consensus, agreement, accuracy, and progress shares use.
    """
    return part * 10_000 // total if total else 0


def tax_cents(subtotal_cents: int, tax_rate_basis_points: int) -> int:
    """Tax on a subtotal at a basis-point rate, round-half-even to cents."""
    return round_half_even_div(subtotal_cents * tax_rate_basis_points, 10_000)


def format_money(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    whole, remainder = divmod(abs(cents), 100)
    return f"{sign}{whole}.{remainder:02d}"
