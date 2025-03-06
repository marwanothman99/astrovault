"""Input validation shared by every domain module.

Validators fail loudly with :class:`ValidationError`; nothing is silently
clamped, defaulted, or corrected. Money is integer USD cents and is parsed
exactly with :class:`~decimal.Decimal` so fractional cents are refused.
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation

from astrovault.errors import denied, refuse

_CODE_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_SHA256_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_DOI_RE = re.compile(r"^10\.\d{4,9}/[^\s]+$")
_CLASSIFIER_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
_VERSION_LABEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")


def require_actor(actor: str | None) -> str:
    """Return a non-blank actor or refuse the mutation."""
    if actor is None or not actor.strip():
        raise refuse(
            "actor_required",
            "an actor is required for every mutation (pass --actor or set ASTROVAULT_ACTOR)",
        )
    return actor.strip()


def _check_length(text: str, field: str, max_length: int) -> str:
    if len(text) > max_length:
        raise refuse("field_too_long", f"{field} must be at most {max_length} characters")
    return text


def require_text(value: str | None, field: str, *, max_length: int = 500) -> str:
    if value is None or not value.strip():
        raise refuse("blank_field", f"{field} must not be blank")
    return _check_length(value.strip(), field, max_length)


def optional_text(value: str | None, field: str, *, max_length: int = 2000) -> str:
    if value is None:
        return ""
    return _check_length(value.strip(), field, max_length)


def require_actor_code(actor: str | None, code: str | None, field: str = "code") -> tuple[str, str]:
    """Validate the actor/code pair every code-keyed mutation starts with."""
    return require_actor(actor), require_code(code, field)


def require_code(value: str | None, field: str = "code") -> str:
    """Codes are stable lowercase identifiers used in scripts and exports."""
    text = require_text(value, field, max_length=64)
    if not _CODE_RE.match(text):
        raise refuse("invalid_code", f"{field} must match [a-z0-9][a-z0-9_-]{{1,63}}: {text!r}")
    return text


def require_codes(**values: str | None) -> tuple[str, ...]:
    """Validate several required codes, naming each field once.

    Keyword names are the field names, so a creator states
    ``site_code, staff_code = require_codes(site_code=site_code,
    staff_code=staff_code)`` instead of restating every field name as
    both variable and validation label. Order is declaration order.
    """
    return tuple(require_code(value, field) for field, value in values.items())


def require_actor_codes(actor: str | None, **values: str | None) -> tuple[str, ...]:
    """Actor plus several required codes, validated in one statement."""
    return (require_actor(actor), *require_codes(**values))


def require_email(value: str | None, field: str = "email") -> str:
    text = require_text(value, field, max_length=254)
    if not _EMAIL_RE.match(text):
        raise refuse("invalid_email", f"{field} is not a valid email address: {text!r}")
    return text


def optional_code(value: str | None, field: str) -> str | None:
    """Validate an optional code filter/reference; None stays None."""
    return require_code(value, field) if value else None


def optional_codes(**values: str | None) -> tuple[str | None, ...]:
    """Optional-code twin of :func:`require_codes`; ``None`` stays None."""
    return tuple(optional_code(value, field) for field, value in values.items())


def optional_choice(value: str | None, choices: tuple[str, ...], field: str) -> str | None:
    """Validate an optional vocabulary filter; None stays None."""
    return require_choice(value, choices, field) if value is not None else None


def optional_int(value: int | None, field: str, *, minimum: int, maximum: int) -> int | None:
    """Validate an optional bounded integer filter; None stays None."""
    if value is None:
        return None
    return require_int(value, field, minimum=minimum, maximum=maximum)


def optional_date(value: str | None, field: str) -> str | None:
    """Validate an optional ISO date, returned as ISO text; None stays None."""
    return parse_date(value, field).isoformat() if value else None


def require_choice(value: str | None, choices: tuple[str, ...], field: str) -> str:
    text = require_text(value, field, max_length=64)
    if text not in choices:
        raise refuse("invalid_choice", f"{field} must be one of {', '.join(choices)}: {text!r}")
    return text


def require_int(value: int | None, field: str, *, minimum: int, maximum: int) -> int:
    if value is None or isinstance(value, bool) or not isinstance(value, int):
        raise refuse("invalid_integer", f"{field} must be an integer")
    if value < minimum or value > maximum:
        raise refuse("out_of_range", f"{field} must be between {minimum} and {maximum}: {value}")
    return value


MAX_ID = 10**12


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


def parse_date(value: str | None, field: str = "date") -> date:
    text = require_text(value, field, max_length=10)
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise refuse(
            "invalid_date", f"{field} must be an ISO date (YYYY-MM-DD): {text!r}"
        ) from None


def parse_datetime(value: str | None, field: str = "datetime") -> datetime:
    """Parse an ISO datetime; naive values are read as UTC, never local time."""
    text = require_text(value, field, max_length=40)
    candidate = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        raise refuse("invalid_datetime", f"{field} must be an ISO datetime: {text!r}") from None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def format_datetime(value: datetime) -> str:
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@dataclass(frozen=True)
class DateRange:
    """An inclusive UTC date range with SQL-ready bound spellings.

    Either bound may be omitted. A timestamp is in range when
    ``fromT00:00:00Z <= value < (to + 1 day)T00:00:00Z``; a date when
    ``from <= value <= to``. Reports, archive search, and calibration
    coverage all share this one definition.
    """

    from_date: date | None
    to_date: date | None

    @property
    def from_ts(self) -> str | None:
        return f"{self.from_date.isoformat()}T00:00:00Z" if self.from_date else None

    @property
    def to_ts_exclusive(self) -> str | None:
        if self.to_date is None:
            return None
        return f"{(self.to_date + timedelta(days=1)).isoformat()}T00:00:00Z"

    def filters(self) -> dict[str, object]:
        return {
            "from_date": self.from_date.isoformat() if self.from_date else None,
            "to_date": self.to_date.isoformat() if self.to_date else None,
        }

    def params(self, prefix: str = "") -> dict[str, object]:
        return {
            f"{prefix}from_ts": self.from_ts,
            f"{prefix}to_ts": self.to_ts_exclusive,
            f"{prefix}from_date": self.from_date.isoformat() if self.from_date else None,
            f"{prefix}to_date": self.to_date.isoformat() if self.to_date else None,
        }


def parse_date_window(
    starts_on: str | None,
    ends_on: str | None,
    *,
    start_field: str = "starts_on",
    end_field: str = "ends_on",
) -> tuple[date, date]:
    """An inclusive date window; a reversed window is refused, never swapped.

    The shared shape behind cycles, survey programs, grants, and
    partner agreements, so the refusal code and wording exist once.
    """
    starts = parse_date(starts_on, start_field)
    ends = parse_date(ends_on, end_field)
    if ends < starts:
        raise refuse(
            "invalid_date_range",
            f"{end_field} {ends.isoformat()} is before {start_field} {starts.isoformat()}",
        )
    return starts, ends


def require_segregated(actor: str, other: object, code: str, message: str) -> None:
    """Segregation of duties: the deciding actor must differ from ``other``.

    One implementation for follow-up approval, data-rights extensions,
    expenditure approval, and in-kind verification; each caller keeps
    its own stable code and wording.
    """
    if actor == other:
        raise denied(code, message)


def add_months(day: date, months: int) -> date:
    """``day`` plus whole calendar months, clamping the day of month.

    Adding months keeps the day where possible and clamps to the
    last day of the target month otherwise, so 2027-01-31 plus one
    month is 2027-02-28 (2028-02-29 in a leap year), never
    2027-03-03. Shared by data-rights embargoes and grant reporting
    schedules.
    """
    months = require_int(months, "months", minimum=0, maximum=1200)
    total = day.year * 12 + (day.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    clamped = min(day.day, calendar.monthrange(year, month)[1])
    return date(year, month, clamped)


def parse_as_of_date(as_of: str | None) -> date:
    """An ``as_of`` date for derived-status reads; default today (UTC)."""
    return parse_date(as_of, "as_of") if as_of else utc_now().date()


def derive_effective_status(
    row: dict[str, object],
    *,
    flag: str,
    derived_status: str,
    date_field: str,
    open_statuses: tuple[str, ...],
    as_of: date | None = None,
) -> dict[str, object]:
    """Flag a row whose stored status has lapsed by date, in place.

    The shared derived-status shape: an active agreement past its end
    date reports ``expired``, an open milestone past its due date
    reports ``overdue``; the stored status is never rewritten and no
    sweeper runs. Adds ``flag``, ``effective_status``, and
    ``<derived_status>_as_of`` to the row.
    """
    moment = as_of or parse_as_of_date(None)
    lapsed = row["status"] in open_statuses and str(row[date_field]) < moment.isoformat()
    row[flag] = lapsed
    row["effective_status"] = derived_status if lapsed else row["status"]
    row[f"{derived_status}_as_of"] = moment.isoformat()
    return row


def parse_range(from_date: str | None, to_date: str | None) -> DateRange:
    """Validate an optional inclusive range; reversed bounds are refused."""
    start = parse_date(from_date, "from_date") if from_date else None
    end = parse_date(to_date, "to_date") if to_date else None
    if start is not None and end is not None and end < start:
        raise refuse(
            "invalid_date_range",
            f"to_date {end.isoformat()} is before from_date {start.isoformat()}",
        )
    return DateRange(start, end)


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


def require_sha256(value: str | None, field: str = "checksum_sha256") -> str:
    """A SHA-256 checksum as 64 hex characters, normalised to lowercase."""
    text = require_text(value, field, max_length=64)
    if not _SHA256_RE.match(text):
        raise refuse("invalid_checksum", f"{field} must be 64 hexadecimal characters: {text!r}")
    return text.lower()


def is_sha256(value: object) -> bool:
    """True when a stored value is already a normalised SHA-256 checksum."""
    return isinstance(value, str) and bool(_SHA256_RE.match(value)) and value == value.lower()


def optional_doi(value: str | None, field: str = "doi") -> str | None:
    """A DOI-shaped identifier (``10.<registrant>/<suffix>``), or None.

    Shape only: the identifier is recorded for citation and is never
    registered with, or resolved through, a DOI agency. A leading
    ``doi:`` prefix or resolver URL is refused rather than stripped,
    so the stored spelling is the bare identifier.
    """
    if not value:
        return None
    text = require_text(value, field, max_length=255)
    if not _DOI_RE.match(text):
        raise refuse(
            "invalid_doi",
            f"{field} must look like 10.<4-9 digit registrant>/<suffix>: {text!r}",
        )
    return text


def require_classifier_id(value: str | None, field: str = "classifier_id") -> str:
    """A public volunteer identifier: lowercase, dot/underscore/dash inside.

    Classifier ids are public by design (they appear in leaderboards),
    so they are validated as stable handles, never as email addresses
    or free text that could carry private contact details.
    """
    text = require_text(value, field, max_length=64)
    if not _CLASSIFIER_RE.match(text):
        raise refuse(
            "invalid_classifier_id",
            f"{field} must match [a-z0-9][a-z0-9._-]{{1,63}}: {text!r}",
        )
    return text


def require_version_label(value: str | None, field: str = "version_label") -> str:
    """A release version label such as ``DR1`` or ``2026.1`` (no spaces)."""
    text = require_text(value, field, max_length=64)
    if not _VERSION_LABEL_RE.match(text):
        raise refuse(
            "invalid_version_label",
            f"{field} must match [A-Za-z0-9][A-Za-z0-9._-]{{0,63}}: {text!r}",
        )
    return text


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


def escape_like(value: str) -> str:
    """Escape LIKE wildcards so user search text matches literally."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def require_minute_aligned(moment: datetime, label: str) -> datetime:
    """Refuse sub-minute timestamps rather than truncating them away."""
    if moment.second or moment.microsecond:
        raise refuse(
            "datetime_not_minute_aligned",
            f"{label} must be aligned to a whole minute: {format_datetime(moment)}",
        )
    return moment


def parse_time_window(
    starts_at: str,
    ends_at: str,
    *,
    max_minutes: int | None = None,
    noun: str = "window",
    too_long_code: str = "window_too_long",
) -> tuple[datetime, datetime, int]:
    """Validate a minute-aligned UTC window; return (starts, ends, minutes).

    Shared by observing runs (at most 24 hours) and maintenance windows:
    sub-minute alignment is refused rather than truncated, so stored
    windows compare exactly as text and as instants.
    """
    starts = require_minute_aligned(parse_datetime(starts_at, "starts_at"), "starts_at")
    ends = require_minute_aligned(parse_datetime(ends_at, "ends_at"), "ends_at")
    minutes = int((ends - starts).total_seconds()) // 60
    if minutes <= 0:
        raise refuse(
            "invalid_time_window",
            f"ends_at {format_datetime(ends)} must be after starts_at {format_datetime(starts)}",
        )
    if max_minutes is not None and minutes > max_minutes:
        raise refuse(too_long_code, f"a {noun} may last at most {max_minutes} minutes: {minutes}")
    return starts, ends, minutes
