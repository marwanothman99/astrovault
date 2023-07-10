"""Input validation shared by every domain module.

Validators fail loudly with :class:`ValidationError`; nothing is silently
clamped, defaulted, or corrected. Money is integer USD cents and is parsed
exactly with :class:`~decimal.Decimal` so fractional cents are refused.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation

from astrovault.errors import ValidationError

_CODE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def require_actor(actor: str | None) -> str:
    """Return a non-blank actor or refuse the mutation."""
    if actor is None or not actor.strip():
        raise ValidationError(
            "an actor is required for every mutation (pass --actor or set ASTROVAULT_ACTOR)",
            code="actor_required",
        )
    return actor.strip()


def _check_length(text: str, field: str, max_length: int) -> str:
    if len(text) > max_length:
        raise ValidationError(
            f"{field} must be at most {max_length} characters", code="field_too_long"
        )
    return text


def require_text(value: str | None, field: str, *, max_length: int = 500) -> str:
    if value is None or not value.strip():
        raise ValidationError(f"{field} must not be blank", code="blank_field")
    return _check_length(value.strip(), field, max_length)


def optional_text(value: str | None, field: str, *, max_length: int = 2000) -> str:
    if value is None:
        return ""
    return _check_length(value.strip(), field, max_length)


def require_code(value: str | None, field: str = "code") -> str:
    """Codes are stable lowercase identifiers used in scripts and exports."""
    text = require_text(value, field, max_length=64)
    if not _CODE_RE.match(text):
        raise ValidationError(
            f"{field} must match [a-z0-9][a-z0-9_-]{{1,63}}: {text!r}", code="invalid_code"
        )
    return text


def require_email(value: str | None, field: str = "email") -> str:
    text = require_text(value, field, max_length=254)
    if not _EMAIL_RE.match(text):
        raise ValidationError(
            f"{field} is not a valid email address: {text!r}", code="invalid_email"
        )
    return text


def require_choice(value: str | None, choices: tuple[str, ...], field: str) -> str:
    text = require_text(value, field, max_length=64)
    if text not in choices:
        raise ValidationError(
            f"{field} must be one of {', '.join(choices)}: {text!r}", code="invalid_choice"
        )
    return text


def require_int(value: int | None, field: str, *, minimum: int, maximum: int) -> int:
    if value is None or isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field} must be an integer", code="invalid_integer")
    if value < minimum or value > maximum:
        raise ValidationError(
            f"{field} must be between {minimum} and {maximum}: {value}", code="out_of_range"
        )
    return value


def require_float(value: float | None, field: str, *, minimum: float, maximum: float) -> float:
    if value is None or isinstance(value, bool) or not isinstance(value, int | float):
        raise ValidationError(f"{field} must be a number", code="invalid_number")
    number = float(value)
    if number != number or number in (float("inf"), float("-inf")):
        raise ValidationError(f"{field} must be finite", code="invalid_number")
    if number < minimum or number > maximum:
        raise ValidationError(
            f"{field} must be between {minimum} and {maximum}: {number}", code="out_of_range"
        )
    return number


def parse_date(value: str | None, field: str = "date") -> date:
    text = require_text(value, field, max_length=10)
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ValidationError(
            f"{field} must be an ISO date (YYYY-MM-DD): {text!r}", code="invalid_date"
        ) from None


def parse_datetime(value: str | None, field: str = "datetime") -> datetime:
    """Parse an ISO datetime; naive values are read as UTC, never local time."""
    text = require_text(value, field, max_length=40)
    candidate = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        raise ValidationError(
            f"{field} must be an ISO datetime: {text!r}", code="invalid_datetime"
        ) from None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def format_datetime(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def parse_money_cents(value: str | None, field: str = "amount") -> int:
    """Parse a USD amount exactly into integer cents; refuse fractions of a cent."""
    text = require_text(value, field, max_length=32)
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise ValidationError(
            f"{field} is not a valid amount: {text!r}", code="invalid_amount"
        ) from None
    if not amount.is_finite():
        raise ValidationError(f"{field} must be finite: {text!r}", code="invalid_amount")
    cents = amount * 100
    if cents != cents.to_integral_value():
        raise ValidationError(
            f"{field} has a fraction of a cent: {text!r}", code="fractional_cents"
        )
    return int(cents)


def parse_hours_to_minutes(value: str | int | None, field: str = "hours") -> int:
    """Parse decimal hours exactly into whole minutes.

    Time is stored and compared as integer minutes everywhere; a value that
    is not a whole number of minutes (``0.01`` hours) is refused rather than
    rounded, and binary floats are refused outright because they cannot
    represent most decimal hours exactly.
    """
    if isinstance(value, bool) or value is None or isinstance(value, float):
        raise ValidationError(
            f"{field} must be given as decimal hours text, not {type(value).__name__}",
            code="invalid_hours",
        )
    if isinstance(value, int):
        return value * 60
    text = require_text(value, field, max_length=32)
    try:
        hours = Decimal(text)
    except InvalidOperation:
        raise ValidationError(
            f"{field} is not a valid number of hours: {text!r}", code="invalid_hours"
        ) from None
    if not hours.is_finite():
        raise ValidationError(f"{field} must be finite: {text!r}", code="invalid_hours")
    minutes = hours * 60
    if minutes != minutes.to_integral_value():
        raise ValidationError(
            f"{field} is not a whole number of minutes: {text!r}",
            code="fractional_minutes",
        )
    return int(minutes)


def estimated_cost_cents(minutes: int, hourly_rate_cents: int) -> int:
    """Exact cost of ``minutes`` at an hourly rate, round-half-even to cents."""
    product = minutes * hourly_rate_cents
    sign = -1 if product < 0 else 1
    quotient, remainder = divmod(abs(product), 60)
    if 2 * remainder > 60 or (2 * remainder == 60 and quotient % 2 == 1):
        quotient += 1
    return sign * quotient


def format_money(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    whole, remainder = divmod(abs(cents), 100)
    return f"{sign}{whole}.{remainder:02d}"


def escape_like(value: str) -> str:
    """Escape LIKE wildcards so user search text matches literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
