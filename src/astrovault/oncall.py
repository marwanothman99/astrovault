"""On-call rota queries, derived from on-call shifts.

There is no separate rota table: an on-call shift is the roster entry,
so overlap/rest/certification rules apply to on-call duty exactly as to
any other shift. ``on_call_at`` answers who covers a site at an instant,
``next_on_call`` the next shift to start, and ``coverage_gaps`` merges
the covering intervals over a range and reports every uncovered span —
a partial answer (CLI exit 1) while any gap stands.
"""

from __future__ import annotations

from datetime import datetime

from astrovault.declarations_coordination import SHIFT_LIVE_STATUSES
from astrovault.store import Store
from astrovault.validation_dates import (
    format_datetime,
    parse_datetime,
    parse_time_window,
    require_minute_aligned,
    utc_now,
)
from astrovault.validation_text import require_code

_LIVE_SQL = ", ".join(f"'{status}'" for status in SHIFT_LIVE_STATUSES)
MAX_GAP_RANGE_MINUTES = 366 * 24 * 60

_SELECT = (
    "SELECT s.code, s.site_code, s.staff_code, m.full_name, s.starts_at, s.ends_at, "
    "s.status FROM shifts s JOIN staff_members m ON m.code = s.staff_code "
)


def _site(store: Store, site_code: str) -> str:
    site_code = require_code(site_code, "site_code")
    store.fetch("sites", site_code, "site")
    return site_code


def _instant(at: str | None) -> datetime:
    if at:
        return require_minute_aligned(parse_datetime(at, "at"), "at")
    return utc_now().replace(second=0, microsecond=0)


def on_call_at(store: Store, *, site_code: str, at: str | None = None) -> dict[str, object]:
    site_code = _site(store, site_code)
    moment = _instant(at)
    stamp = format_datetime(moment)
    rows = store.query(
        _SELECT
        + f"WHERE s.site_code = ? AND s.shift_kind = 'on-call' AND s.status IN ({_LIVE_SQL}) "
        "AND s.starts_at <= ? AND s.ends_at > ? ORDER BY s.starts_at, s.code",
        (site_code, stamp, stamp),
    )
    return {
        "site_code": site_code,
        "at": stamp,
        "on_call": rows,
        "staff_codes": [row["staff_code"] for row in rows],
        "covered": bool(rows),
    }


def next_on_call(store: Store, *, site_code: str, at: str | None = None) -> dict[str, object]:
    """The next on-call shift starting strictly after the instant."""
    site_code = _site(store, site_code)
    moment = _instant(at)
    stamp = format_datetime(moment)
    row = store.query_one(
        _SELECT
        + f"WHERE s.site_code = ? AND s.shift_kind = 'on-call' AND s.status IN ({_LIVE_SQL}) "
        "AND s.starts_at > ? ORDER BY s.starts_at, s.code LIMIT 1",
        (site_code, stamp),
    )
    return {"site_code": site_code, "at": stamp, "next": row, "found": row is not None}


def coverage_gaps(
    store: Store, *, site_code: str, starts_at: str, ends_at: str
) -> dict[str, object]:
    site_code = _site(store, site_code)
    starts, ends, minutes = parse_time_window(
        starts_at,
        ends_at,
        max_minutes=MAX_GAP_RANGE_MINUTES,
        noun="on-call coverage range",
        too_long_code="oncall_range_too_long",
    )
    rows = store.query(
        "SELECT starts_at, ends_at FROM shifts WHERE site_code = ? "  # noqa: S608
        f"AND shift_kind = 'on-call' AND status IN ({_LIVE_SQL}) "
        "AND starts_at < ? AND ends_at > ? ORDER BY starts_at, ends_at",
        (site_code, format_datetime(ends), format_datetime(starts)),
    )
    gaps: list[dict[str, object]] = []
    cursor = starts
    for row in rows:
        cover_start = max(parse_datetime(str(row["starts_at"]), "starts_at"), starts)
        cover_end = min(parse_datetime(str(row["ends_at"]), "ends_at"), ends)
        if cover_start > cursor:
            gaps.append(_gap(cursor, cover_start))
        cursor = max(cursor, cover_end)
    if cursor < ends:
        gaps.append(_gap(cursor, ends))
    gap_minutes = sum(int(str(gap["duration_minutes"])) for gap in gaps)
    return {
        "site_code": site_code,
        "starts_at": format_datetime(starts),
        "ends_at": format_datetime(ends),
        "range_minutes": minutes,
        "covered_minutes": minutes - gap_minutes,
        "gap_minutes": gap_minutes,
        "gaps": gaps,
        "gap_count": len(gaps),
        "fully_covered": not gaps,
    }


def _gap(starts: datetime, ends: datetime) -> dict[str, object]:
    return {
        "starts_at": format_datetime(starts),
        "ends_at": format_datetime(ends),
        "duration_minutes": int((ends - starts).total_seconds()) // 60,
    }
