"""Cross-cutting staff-operations views: matrix, calendar, site brief.

These read models join the staff domains for the questions a duty
manager actually asks at the start of a night: who holds which
certification today, what does the roster look like in a calendar, and
what needs attention at one site on one date. They write nothing; every
number is derived from the same tables and rules the mutating commands
enforce, so a brief can never disagree with the roster it summarises.
"""

from __future__ import annotations

import json
from typing import cast

from astrovault import handovers, nightlog, oncall, roster_reports, staffing
from astrovault import staff as staff_domain
from astrovault.errors import refuse
from astrovault.registry_list import equals_clauses, page_bounds
from astrovault.store import Row, Store
from astrovault.validation_dates import format_datetime, parse_date, parse_range, utc_now
from astrovault.validation_text import optional_choice, optional_code, require_code
from astrovault.vocab_coordination import CERTIFICATIONS, SHIFT_KINDS, STAFF_ROLES


def certification_matrix(
    store: Store,
    *,
    as_of: str | None = None,
    staff_role: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, object]:
    """Latest certification status per active member, pivoted by kind.

    A member who never held a certification reads ``missing`` for it,
    distinct from ``expired``: the first needs training booked, the
    second a renewal. Departed members are absent; on-leave members
    stay, because their renewals still fall due while they are away.
    """
    on = parse_date(as_of, "as_of") if as_of else utc_now().date()
    role = optional_choice(staff_role, STAFF_ROLES, "staff_role")
    limit, offset = _page(limit, offset)
    fragment, params = equals_clauses({"staff_role": role})
    where = "FROM staff_members WHERE status != 'departed' AND " + fragment
    members = store.query(
        "SELECT code, full_name, staff_role, home_site_code, status "
        + where
        + " ORDER BY code LIMIT :limit OFFSET :offset",
        {**params, "limit": limit, "offset": offset},
    )
    counted = store.query_one("SELECT COUNT(*) AS n " + where, params)
    latest = _latest_certifications(store, [str(member["code"]) for member in members])
    rows = [_matrix_row(member, latest, on) for member in members]
    return {
        "as_of": on.isoformat(),
        "certifications": list(CERTIFICATIONS),
        "rows": rows,
        "total": int(counted["n"]) if counted else 0,
        "members_with_expired": sum(1 for row in rows if row["expired_count"]),
    }


def _page(limit: int, offset: int) -> tuple[int, int]:
    return page_bounds(limit, offset)


def _latest_certifications(store: Store, staff_codes: list[str]) -> dict[tuple[str, str], Row]:
    if not staff_codes:
        return {}
    rows = store.query(
        "SELECT c.* FROM staff_certifications c "
        "WHERE c.staff_code IN (SELECT value FROM json_each(?)) AND c.id = ("
        "SELECT c2.id FROM staff_certifications c2 "
        "WHERE c2.staff_code = c.staff_code AND c2.certification = c.certification "
        "ORDER BY c2.expires_on DESC, c2.id DESC LIMIT 1)",
        (json.dumps(list(staff_codes)),),
    )
    return {(str(row["staff_code"]), str(row["certification"])): row for row in rows}


def _matrix_row(member: Row, latest: dict[tuple[str, str], Row], on: object) -> Row:
    held: dict[str, object] = {}
    valid = expired = 0
    for certification in CERTIFICATIONS:
        record = latest.get((str(member["code"]), certification))
        if record is None:
            held[certification] = {"status": "missing", "expires_on": None}
            continue
        enriched = staff_domain.enrich_certification(dict(record), on)  # type: ignore[arg-type]
        held[certification] = {
            "status": enriched["certification_status"],
            "expires_on": enriched["expires_on"],
            "days_until_expiry": enriched["days_until_expiry"],
        }
        valid += enriched["certification_status"] == "valid"
        expired += enriched["certification_status"] == "expired"
    return {
        "staff_code": member["code"],
        "full_name": member["full_name"],
        "staff_role": member["staff_role"],
        "home_site_code": member["home_site_code"],
        "member_status": member["status"],
        "certifications": held,
        "valid_count": valid,
        "expired_count": expired,
    }


def roster_calendar(
    store: Store,
    *,
    from_date: str,
    to_date: str,
    site_code: str | None = None,
    staff_code: str | None = None,
    shift_kind: str | None = None,
) -> dict[str, object]:
    """The roster as an iCalendar document operators can import.

    Live shifts overlapping the range become VEVENTs in UTC; cancelled
    and no-show shifts are omitted, because a calendar that still shows
    a cancelled night shift creates the confusion it exists to prevent.
    Text is escaped and lines folded per RFC 5545.
    """
    span = parse_range(from_date, to_date)
    if span.from_date is None or span.to_date is None:
        raise refuse("invalid_date_range", "calendar range needs both dates")
    if (span.to_date - span.from_date).days > 366:
        raise refuse("calendar_range_too_long", "calendar range spans more than a year")
    site = optional_code(site_code, "site_code")
    if site is not None:
        store.fetch("sites", site, "site")
    member = optional_code(staff_code, "staff_code")
    if member is not None:
        store.fetch("staff_members", member, "staff_member")
    kind = optional_choice(shift_kind, SHIFT_KINDS, "shift_kind")
    shifts = store.query(
        "SELECT s.*, m.full_name FROM shifts s "
        "JOIN staff_members m ON m.code = s.staff_code "
        "WHERE s.status IN ('scheduled', 'active', 'completed') "
        "AND (:site_code IS NULL OR s.site_code = :site_code) "
        "AND (:staff_code IS NULL OR s.staff_code = :staff_code) "
        "AND (:shift_kind IS NULL OR s.shift_kind = :shift_kind) "
        "AND s.starts_at < :to_ts AND s.ends_at > :from_ts "
        "ORDER BY s.starts_at, s.code LIMIT 5000",
        {
            "site_code": site,
            "staff_code": member,
            "shift_kind": kind,
            "from_ts": span.from_ts,
            "to_ts": span.to_ts_exclusive,
        },
    )
    stamp = _ical_stamp(format_datetime(utc_now()))
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Astrovault//Roster//EN"]
    for shift in shifts:
        lines.extend(_vevent(shift, stamp))
    lines.append("END:VCALENDAR")
    calendar = "\r\n".join(_fold(line) for line in lines) + "\r\n"
    return {
        "from_date": span.from_date.isoformat(),
        "to_date": span.to_date.isoformat(),
        "site_code": site,
        "staff_code": member,
        "event_count": len(shifts),
        "calendar": calendar,
    }


def _ical_stamp(timestamp: str) -> str:
    return timestamp.replace("-", "").replace(":", "")


def _escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def _fold(line: str) -> str:
    if len(line.encode()) <= 75:
        return line
    chunks, current = [], ""
    for char in line:
        if len((current + char).encode()) > 74:
            chunks.append(current)
            current = " " + char
        else:
            current += char
    chunks.append(current)
    return "\r\n".join(chunks)


def _vevent(shift: Row, stamp: str) -> list[str]:
    summary = (
        f"{shift['shift_kind']} shift: {shift['full_name']} "
        f"({shift['staff_code']}) at {shift['site_code']}"
    )
    details = [f"Shift {shift['code']} ({shift['status']})"]
    if shift["required_certification"]:
        details.append(f"requires {shift['required_certification']}")
    if shift["notes"]:
        details.append(str(shift["notes"]))
    return [
        "BEGIN:VEVENT",
        f"UID:{shift['code']}@astrovault",
        f"DTSTAMP:{stamp}",
        f"DTSTART:{_ical_stamp(str(shift['starts_at']))}",
        f"DTEND:{_ical_stamp(str(shift['ends_at']))}",
        f"SUMMARY:{_escape(summary)}",
        f"LOCATION:{_escape(str(shift['site_code']))}",
        f"DESCRIPTION:{_escape('; '.join(details))}",
        "END:VEVENT",
    ]


def site_brief(store: Store, *, site_code: str, on_date: str | None = None) -> dict[str, object]:
    """One site's operating picture for a date, assembled from the domains.

    Coverage, on-call cover at midday, open handovers with unseen
    critical items, the day's night-log entries, pending swaps, and
    certifications expiring within a month for staff based at the site.
    ``needs_attention`` is the partial-answer flag: understaffed, an
    unacknowledged critical item, or nobody on call.
    """
    site_code = require_code(site_code, "site_code")
    site = store.fetch("sites", site_code, "site")
    day = parse_date(on_date, "on_date") if on_date else utc_now().date()
    coverage = staffing.coverage_report(store, site_code=site_code, on_date=day.isoformat())
    on_call = oncall.on_call_at(store, site_code=site_code, at=f"{day.isoformat()}T12:00:00Z")
    digest = handovers.open_handover_digest(store, site_code=site_code)
    entries, entry_total = nightlog.list_entries(
        store, site_code=site_code, log_date=day.isoformat(), limit=20
    )
    swaps = store.query_one(
        "SELECT COUNT(*) AS n FROM swap_requests w JOIN shifts s ON s.code = w.shift_code "
        "WHERE s.site_code = ? AND w.status = 'pending'",
        (site_code,),
    )
    expiry = roster_reports.certification_expiry_report(
        store, as_of=day.isoformat(), within_days=30, limit=500
    )
    based_here = {
        str(row["code"])
        for row in store.query(
            "SELECT code FROM staff_members WHERE home_site_code = ?", (site_code,)
        )
    }
    expiring = [row for row in cast(list[Row], expiry["rows"]) if row["staff_code"] in based_here]
    attention = bool(
        coverage["understaffed"] or digest["unacknowledged_critical"] or not on_call["covered"]
    )
    return {
        "site_code": site_code,
        "site_name": site["name"],
        "site_status": site["status"],
        "date": day.isoformat(),
        "coverage": coverage,
        "on_call": on_call,
        "open_handovers": digest["open_handovers"],
        "unacknowledged_critical": digest["unacknowledged_critical"],
        "night_log_entries": entries,
        "night_log_total": entry_total,
        "pending_swaps": int(swaps["n"]) if swaps else 0,
        "expiring_certifications": expiring,
        "needs_attention": attention,
    }
