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

from astrovault import validation_dates as vd
from astrovault.store import Store
from astrovault.validation_text import require_code
from astrovault.vocab_coordination import SHIFT_LIVE_STATUSES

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
        return vd.require_minute_aligned(vd.parse_datetime(at, "at"), "at")
    return vd.utc_now().replace(second=0, microsecond=0)


def on_call_at(store: Store, *, site_code: str, at: str | None = None) -> dict[str, object]:
    site_code = _site(store, site_code)
    moment = _instant(at)
    stamp = vd.format_datetime(moment)
    rows = store.query(
        _SELECT + "WHERE s.site_code = ? AND s.shift_kind = 'on-call' "
        "AND s.status IN (?, ?, ?) "
        "AND s.starts_at <= ? AND s.ends_at > ? ORDER BY s.starts_at, s.code",
        (site_code, *SHIFT_LIVE_STATUSES, stamp, stamp),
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
    stamp = vd.format_datetime(moment)
    row = store.query_one(
        _SELECT + "WHERE s.site_code = ? AND s.shift_kind = 'on-call' "
        "AND s.status IN (?, ?, ?) "
        "AND s.starts_at > ? ORDER BY s.starts_at, s.code LIMIT 1",
        (site_code, *SHIFT_LIVE_STATUSES, stamp),
    )
    return {"site_code": site_code, "at": stamp, "next": row, "found": row is not None}


def coverage_gaps(
    store: Store, *, site_code: str, starts_at: str, ends_at: str
) -> dict[str, object]:
    site_code = _site(store, site_code)
    starts, ends, minutes = vd.parse_time_window(
        starts_at,
        ends_at,
        max_minutes=MAX_GAP_RANGE_MINUTES,
        noun="on-call coverage range",
        too_long_code="oncall_range_too_long",
    )
    rows = store.query(
        "SELECT starts_at, ends_at FROM shifts WHERE site_code = ? "
        "AND shift_kind = 'on-call' AND status IN (?, ?, ?) "
        "AND starts_at < ? AND ends_at > ? ORDER BY starts_at, ends_at",
        (
            site_code,
            *SHIFT_LIVE_STATUSES,
            vd.format_datetime(ends),
            vd.format_datetime(starts),
        ),
    )
    gaps: list[dict[str, object]] = []
    cursor = starts
    for row in rows:
        cover_start = max(vd.parse_datetime(str(row["starts_at"]), "starts_at"), starts)
        cover_end = min(vd.parse_datetime(str(row["ends_at"]), "ends_at"), ends)
        if cover_start > cursor:
            gaps.append(_gap(cursor, cover_start))
        cursor = max(cursor, cover_end)
    if cursor < ends:
        gaps.append(_gap(cursor, ends))
    gap_minutes = sum(int(str(gap["duration_minutes"])) for gap in gaps)
    return {
        "site_code": site_code,
        "starts_at": vd.format_datetime(starts),
        "ends_at": vd.format_datetime(ends),
        "range_minutes": minutes,
        "covered_minutes": minutes - gap_minutes,
        "gap_minutes": gap_minutes,
        "gaps": gaps,
        "gap_count": len(gaps),
        "fully_covered": not gaps,
    }


def _gap(starts: datetime, ends: datetime) -> dict[str, object]:
    return {
        "starts_at": vd.format_datetime(starts),
        "ends_at": vd.format_datetime(ends),
        "duration_minutes": int((ends - starts).total_seconds()) // 60,
    }
