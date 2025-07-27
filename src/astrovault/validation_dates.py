"""Date and time validation: ISO dates, UTC datetimes, and ranges.

Naive datetimes are read as UTC, never local time; sub-minute
timestamps are refused rather than truncated. See
``validation_text`` and ``validation_numbers`` for the sibling
validators.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from astrovault.errors import refuse
from astrovault.validation_numbers import require_int
from astrovault.validation_text import require_text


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


def optional_date(value: str | None, field: str) -> str | None:
    """Validate an optional ISO date, returned as ISO text; None stays None."""
    return parse_date(value, field).isoformat() if value else None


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


def add_calendar_months(day: date, months: int) -> date:
    """``day`` plus calendar months, clamping the day of month.

    Adding months keeps the day where possible and clamps to the
    last day of the target month otherwise, so 2027-01-31 plus one
    month is 2027-02-28 (2028-02-29 in a leap year), never
    2027-03-03. The unbounded arithmetic core shared by embargoes,
    grant schedules, mirror degradation, and publication impact;
    callers with a declared bound validate before calling.
    """
    total = day.year * 12 + (day.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    clamped = min(day.day, calendar.monthrange(year, month)[1])
    return date(year, month, clamped)


def add_months(day: date, months: int) -> date:
    """Bounded :func:`add_calendar_months` for declared month counts."""
    return add_calendar_months(day, require_int(months, "months", minimum=0, maximum=1200))


def whole_calendar_months(start: date, end: date) -> int:
    """Whole calendar months from ``start`` to ``end`` (may be negative).

    The largest count whose clamped monthly anniversary is not after
    ``end``: 2027-01-31 to 2027-02-28 is one whole month, to
    2027-02-27 is none. Before ``start`` the count is the negated
    whole months of the reversed span.
    """
    if end < start:
        return -whole_calendar_months(end, start)
    whole = (end.year - start.year) * 12 + (end.month - start.month)
    while add_calendar_months(start, whole) > end:
        whole -= 1
    return whole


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
