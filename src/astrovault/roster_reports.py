"""Roster reports: workload minutes and certification expiry horizons.

Workload attributes each shift to the UTC date it starts on and breaks
night and on-call minutes out of the total, because those carry the
fatigue and allowance consequences. The expiry report considers only
each member's latest certificate per certification, so a renewal never
leaves its expired predecessor alarming on the worklist.
"""

from __future__ import annotations

from datetime import timedelta

from astrovault import shifts as shifts_domain
from astrovault import staff as staff_domain
from astrovault import validation_dates as vd
from astrovault import validation_text as vt
from astrovault.errors import ConflictError, NotFoundError
from astrovault.registry_list import page_bounds, paged_rows
from astrovault.store import Row, Store
from astrovault.validation_numbers import require_int
from astrovault.vocab_coordination import CERTIFICATIONS, SHIFT_KINDS, SHIFT_LIVE_STATUSES, STAFF_ROLES


def workload_report(
    store: Store,
    *,
    from_date: str,
    to_date: str,
    site_code: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, object]:
    """Rostered minutes and shift outcomes per staff member over a range.

    Shifts are attributed to the UTC date they start on. Live shifts
    (scheduled/active/completed) contribute their full window minutes;
    cancelled and no-show shifts contribute none but are counted, so a
    roster that keeps collapsing is visible beside the minutes worked.
    Night and on-call minutes are broken out because they carry the
    fatigue and allowance consequences operators actually review.
    """
    span = vd.parse_range(from_date, to_date)
    site = vt.optional_code(site_code, "site_code")
    if site is not None:
        store.fetch("sites", site, "site")
    params: dict[str, object] = {
        "site": site,
        "from_ts": span.from_ts,
        "to_ts": span.to_ts_exclusive,
        **{f"live_{index}": status for index, status in enumerate(SHIFT_LIVE_STATUSES)},
    }
    limit, offset = page_bounds(limit, offset)
    # Literal queries throughout: live statuses are bound named
    # parameters, the grouped shape is a named CTE written in full.
    rows = store.query(
        """
        SELECT s.staff_code, m.full_name, m.staff_role,
          SUM(CASE WHEN s.status IN (:live_0, :live_1, :live_2)
                   THEN 1 ELSE 0 END) AS shift_count,
          COALESCE(SUM(CASE WHEN s.status IN (:live_0, :live_1, :live_2)
            THEN CAST((julianday(s.ends_at) - julianday(s.starts_at))
                      * 1440 + 0.5 AS INTEGER) END), 0) AS total_minutes,
          COALESCE(SUM(CASE WHEN s.status IN (:live_0, :live_1, :live_2)
                             AND s.shift_kind = 'night'
            THEN CAST((julianday(s.ends_at) - julianday(s.starts_at))
                      * 1440 + 0.5 AS INTEGER) END), 0) AS night_minutes,
          COALESCE(SUM(CASE WHEN s.status IN (:live_0, :live_1, :live_2)
                             AND s.shift_kind = 'on-call'
            THEN CAST((julianday(s.ends_at) - julianday(s.starts_at))
                      * 1440 + 0.5 AS INTEGER) END), 0) AS on_call_minutes,
          SUM(CASE WHEN s.status = 'completed' THEN 1 ELSE 0 END)
            AS completed_count,
          SUM(CASE WHEN s.status = 'cancelled' THEN 1 ELSE 0 END)
            AS cancelled_count,
          SUM(CASE WHEN s.status = 'no-show' THEN 1 ELSE 0 END)
            AS no_show_count
        FROM shifts s JOIN staff_members m ON m.code = s.staff_code
        WHERE (:site IS NULL OR s.site_code = :site)
          AND (:from_ts IS NULL OR s.starts_at >= :from_ts)
          AND (:to_ts IS NULL OR s.starts_at < :to_ts)
        GROUP BY s.staff_code, m.full_name, m.staff_role
        ORDER BY total_minutes DESC, s.staff_code
        LIMIT :limit OFFSET :offset
        """,
        {**params, "limit": limit, "offset": offset},
    )
    counted = store.query_one(
        """
        SELECT COUNT(*) AS n FROM (
          SELECT 1 FROM shifts s
          JOIN staff_members m ON m.code = s.staff_code
          WHERE (:site IS NULL OR s.site_code = :site)
            AND (:from_ts IS NULL OR s.starts_at >= :from_ts)
            AND (:to_ts IS NULL OR s.starts_at < :to_ts)
          GROUP BY s.staff_code, m.full_name, m.staff_role)
        """,
        params,
    )
    total = int(counted["n"]) if counted else 0
    totals = store.query_one(
        """
        SELECT COUNT(DISTINCT s.staff_code) AS staff_count,
          COALESCE(SUM(CASE WHEN s.status IN (:live_0, :live_1, :live_2)
            THEN CAST((julianday(s.ends_at) - julianday(s.starts_at))
                      * 1440 + 0.5 AS INTEGER) END), 0) AS total_minutes,
          SUM(CASE WHEN s.status IN (:live_0, :live_1, :live_2)
                   THEN 1 ELSE 0 END) AS shift_count
        FROM shifts s
        WHERE (:site IS NULL OR s.site_code = :site)
          AND (:from_ts IS NULL OR s.starts_at >= :from_ts)
          AND (:to_ts IS NULL OR s.starts_at < :to_ts)
        """,
        params,
    )
    return {
        "from_date": span.from_date.isoformat() if span.from_date else None,
        "to_date": span.to_date.isoformat() if span.to_date else None,
        "site_code": site,
        "rows": rows,
        "total": total,
        "totals": {
            "staff_count": int(totals["staff_count"]) if totals else 0,
            "shift_count": int(totals["shift_count"] or 0) if totals else 0,
            "total_minutes": int(totals["total_minutes"]) if totals else 0,
        },
    }


def certification_expiry_report(
    store: Store,
    *,
    as_of: str | None = None,
    within_days: int = 30,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, object]:
    """Certifications expired or expiring within a horizon, soonest first.

    Only each member's latest certificate per certification counts: a
    renewal supersedes the expired row it replaced, so the report never
    alarms over history. ``expired_count`` drives the CLI's partial
    exit; expiring-soon rows are the renewal worklist.
    """
    on = vd.parse_date(as_of, "as_of") if as_of else vd.utc_now().date()
    within_days = require_int(within_days, "within_days", minimum=0, maximum=3650)
    horizon = (on + timedelta(days=within_days)).isoformat()
    rows, total = paged_rows(
        store,
        select=("c.staff_code, m.full_name, c.certification, c.issued_on, c.expires_on"),
        from_sql=("FROM staff_certifications c JOIN staff_members m ON m.code = c.staff_code"),
        where=(
            "WHERE m.status != 'departed' AND c.expires_on <= :horizon "
            "AND c.id = (SELECT c2.id FROM staff_certifications c2 "
            "WHERE c2.staff_code = c.staff_code AND c2.certification = c.certification "
            "ORDER BY c2.expires_on DESC, c2.id DESC LIMIT 1)"
        ),
        params={"horizon": horizon},
        order_by="c.expires_on, c.staff_code, c.certification",
        page=(limit, offset),
    )
    for row in rows:
        staff_domain.enrich_certification(row, on)
    expired = sum(1 for row in rows if row["certification_status"] == "expired")
    return {
        "as_of": on.isoformat(),
        "within_days": within_days,
        "rows": rows,
        "total": total,
        "expired_count": expired,
        "expiring_count": len(rows) - expired,
    }


def available_staff(
    store: Store,
    *,
    site_code: str,
    shift_kind: str,
    starts_at: str,
    ends_at: str,
    required_certification: str | None = None,
    staff_role: str | None = None,
) -> dict[str, object]:
    """Who could take a proposed shift, and why everyone else cannot.

    Every active member (optionally one role) is run through the exact
    eligibility checks shift creation applies — length, certification,
    overlap, rest — so the answer never promises someone the roster
    would then refuse. Exclusions are summarised by refusal code: a
    coordinator sees at a glance whether the bench is empty because of
    rest rules or missing certifications.
    """
    site_code = vt.require_code(site_code, "site_code")
    shifts_domain.require_live_site(store, site_code)
    shift_kind = vt.require_choice(shift_kind, SHIFT_KINDS, "shift_kind")
    starts, ends, minutes = vd.parse_time_window(starts_at, ends_at, noun="shift")
    certification = vt.optional_choice(
        required_certification, CERTIFICATIONS, "required_certification"
    )
    role = vt.optional_choice(staff_role, STAFF_ROLES, "staff_role")
    members = store.query(
        "SELECT * FROM staff_members WHERE status = 'active' "
        "AND (:role IS NULL OR staff_role = :role) ORDER BY code LIMIT 500",
        {"role": role},
    )
    available: list[Row] = []
    excluded: dict[str, int] = {}
    for member in members:
        try:
            shifts_domain.check_shift_eligibility(
                store, member, starts, ends, minutes, certification
            )
        except ConflictError as error:
            excluded[error.code] = excluded.get(error.code, 0) + 1
        else:
            available.append(
                {
                    "staff_code": member["code"],
                    "full_name": member["full_name"],
                    "staff_role": member["staff_role"],
                    "home_site_code": member["home_site_code"],
                    "at_home_site": member["home_site_code"] == site_code,
                }
            )
    return {
        "site_code": site_code,
        "shift_kind": shift_kind,
        "starts_at": vd.format_datetime(starts),
        "ends_at": vd.format_datetime(ends),
        "duration_minutes": minutes,
        "required_certification": certification,
        "available": available,
        "available_count": len(available),
        "excluded_by_reason": excluded,
    }


def check_shift_candidate(
    store: Store,
    *,
    staff_code: str,
    site_code: str,
    shift_kind: str,
    starts_at: str,
    ends_at: str,
    required_certification: str | None = None,
) -> dict[str, object]:
    """Dry-run a proposed shift: would the roster accept it, and why not?

    Runs exactly the creation checks (active staff, live site, length,
    certification, overlap, rest) without writing, so a coordinator can
    test a roster change before committing it. A refusal is a partial
    answer carrying the typed code creation would have raised.
    """
    staff_code, site_code = vt.require_codes(staff_code=staff_code, site_code=site_code)
    shift_kind = vt.require_choice(shift_kind, SHIFT_KINDS, "shift_kind")
    starts, ends, minutes = vd.parse_time_window(starts_at, ends_at, noun="shift")
    certification = vt.optional_choice(
        required_certification, CERTIFICATIONS, "required_certification"
    )
    result: dict[str, object] = {
        "staff_code": staff_code,
        "site_code": site_code,
        "shift_kind": shift_kind,
        "starts_at": vd.format_datetime(starts),
        "ends_at": vd.format_datetime(ends),
        "duration_minutes": minutes,
        "ok": True,
        "conflict_code": None,
        "message": "shift can be rostered as proposed",
    }
    try:
        shifts_domain.require_rosterable(
            store, site_code, staff_code, starts, ends, minutes, certification
        )
    except (ConflictError, NotFoundError) as error:
        result.update(ok=False, conflict_code=error.code, message=error.message)
    return result
