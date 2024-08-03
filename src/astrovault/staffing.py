"""Site staffing requirements, coverage, workload, and expiry reports.

A requirement is one site's minimum roster for one shift kind. Coverage
compares, per kind, the distinct staff rostered on a UTC date (a shift
counts on every date it overlaps, so a night shift crossing midnight
covers both evenings' reports) against that minimum. Cancelled and
no-show shifts never count. Understaffing is a partial answer, not an
error: the report prints in full and the CLI exits 1.
"""

from __future__ import annotations

from datetime import timedelta

from astrovault import registry_common as rc
from astrovault import staff as staff_domain
from astrovault import validation as v
from astrovault.declarations import SHIFT_KINDS, SHIFT_LIVE_STATUSES
from astrovault.store import Row, Store

_LIVE_SQL = ", ".join(f"'{status}'" for status in SHIFT_LIVE_STATUSES)


def set_staffing_requirement(
    store: Store, *, actor: str, site_code: str, shift_kind: str, min_staff: int
) -> Row:
    """Configure one site's minimum roster for a shift kind (upsert)."""
    actor = v.require_actor(actor)
    site_code = v.require_code(site_code, "site_code")
    shift_kind = v.require_choice(shift_kind, SHIFT_KINDS, "shift_kind")
    min_staff = v.require_int(min_staff, "min_staff", minimum=0, maximum=100)
    with store.transaction():
        store.fetch("sites", site_code, "site")
        stamp = rc.now_text()
        store.conn.execute(
            "INSERT INTO site_staffing_requirements"
            "(site_code, shift_kind, min_staff, created_at, updated_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT(site_code, shift_kind) DO UPDATE SET "
            "min_staff = excluded.min_staff, updated_at = excluded.updated_at",
            (site_code, shift_kind, min_staff, stamp, stamp),
        )
        store.audit(
            actor,
            "staffing_requirement.set",
            "site",
            site_code,
            {"shift_kind": shift_kind, "min_staff": min_staff},
        )
        row = store.query_one(
            "SELECT * FROM site_staffing_requirements WHERE site_code = ? AND shift_kind = ?",
            (site_code, shift_kind),
        )
        assert row is not None  # noqa: S101 - just upserted in this transaction
        return row


def list_staffing_requirements(
    store: Store, *, site_code: str | None = None, limit: int = 100, offset: int = 0
) -> tuple[list[Row], int]:
    return rc.paged_rows(
        store,
        select="*",
        from_sql="FROM site_staffing_requirements",
        where="WHERE (:site IS NULL OR site_code = :site)",
        params={"site": v.optional_code(site_code, "site_code")},
        order_by="site_code, shift_kind",
        limit=limit,
        offset=offset,
    )


def coverage_report(
    store: Store, *, site_code: str, on_date: str, shift_kind: str | None = None
) -> dict[str, object]:
    """Rostered distinct staff vs configured minimum, per kind, one date."""
    site_code = v.require_code(site_code, "site_code")
    store.fetch("sites", site_code, "site")
    day = v.parse_date(on_date, "on_date")
    kind_filter = v.optional_choice(shift_kind, SHIFT_KINDS, "shift_kind")
    day_start = f"{day.isoformat()}T00:00:00Z"
    day_end = f"{(day + timedelta(days=1)).isoformat()}T00:00:00Z"
    requirements = {
        str(row["shift_kind"]): int(row["min_staff"])
        for row in store.query(
            "SELECT shift_kind, min_staff FROM site_staffing_requirements WHERE site_code = ?",
            (site_code,),
        )
    }
    rostered = {
        str(row["shift_kind"]): int(row["n"])
        for row in store.query(
            "SELECT shift_kind, COUNT(DISTINCT staff_code) AS n FROM shifts "  # noqa: S608
            f"WHERE site_code = ? AND status IN ({_LIVE_SQL}) "
            "AND starts_at < ? AND ends_at > ? GROUP BY shift_kind",
            (site_code, day_end, day_start),
        )
    }
    kinds = [kind_filter] if kind_filter else list(SHIFT_KINDS)
    rows = []
    for kind in kinds:
        minimum = requirements.get(kind, 0)
        actual = rostered.get(kind, 0)
        rows.append(
            {
                "shift_kind": kind,
                "min_staff": minimum,
                "rostered_staff": actual,
                "deficit": max(minimum - actual, 0),
                "understaffed": actual < minimum,
            }
        )
    understaffed = sum(1 for row in rows if row["understaffed"])
    return {
        "site_code": site_code,
        "date": day.isoformat(),
        "rows": rows,
        "understaffed_kinds": understaffed,
        "understaffed": understaffed > 0,
    }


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
    span = v.parse_range(from_date, to_date)
    site = v.optional_code(site_code, "site_code")
    if site is not None:
        store.fetch("sites", site, "site")
    params: dict[str, object] = {
        "site": site,
        "from_ts": span.from_ts,
        "to_ts": span.to_ts_exclusive,
    }
    where = (
        "WHERE (:site IS NULL OR s.site_code = :site) "
        "AND (:from_ts IS NULL OR s.starts_at >= :from_ts) "
        "AND (:to_ts IS NULL OR s.starts_at < :to_ts)"
    )
    minutes = "CAST((julianday(s.ends_at) - julianday(s.starts_at)) * 1440 + 0.5 AS INTEGER)"
    live = f"s.status IN ({_LIVE_SQL})"
    select = (
        "s.staff_code, m.full_name, m.staff_role, "
        f"SUM(CASE WHEN {live} THEN 1 ELSE 0 END) AS shift_count, "
        f"COALESCE(SUM(CASE WHEN {live} THEN {minutes} END), 0) AS total_minutes, "
        f"COALESCE(SUM(CASE WHEN {live} AND s.shift_kind = 'night' "
        f"THEN {minutes} END), 0) AS night_minutes, "
        f"COALESCE(SUM(CASE WHEN {live} AND s.shift_kind = 'on-call' "
        f"THEN {minutes} END), 0) AS on_call_minutes, "
        "SUM(CASE WHEN s.status = 'completed' THEN 1 ELSE 0 END) AS completed_count, "
        "SUM(CASE WHEN s.status = 'cancelled' THEN 1 ELSE 0 END) AS cancelled_count, "
        "SUM(CASE WHEN s.status = 'no-show' THEN 1 ELSE 0 END) AS no_show_count"
    )
    limit, offset = rc.page_bounds(limit, offset)
    grouped = (
        "FROM shifts s JOIN staff_members m ON m.code = s.staff_code "
        f"{where} GROUP BY s.staff_code, m.full_name, m.staff_role"
    )
    rows = store.query(
        f"SELECT {select} {grouped} ORDER BY total_minutes DESC, s.staff_code "
        "LIMIT :limit OFFSET :offset",
        {**params, "limit": limit, "offset": offset},
    )
    counted = store.query_one(
        f"SELECT COUNT(*) AS n FROM (SELECT 1 {grouped})",  # noqa: S608
        params,
    )
    total = int(counted["n"]) if counted else 0
    totals = store.query_one(
        f"SELECT COUNT(DISTINCT s.staff_code) AS staff_count, "  # noqa: S608
        f"COALESCE(SUM(CASE WHEN {live} THEN {minutes} END), 0) AS total_minutes, "
        f"SUM(CASE WHEN {live} THEN 1 ELSE 0 END) AS shift_count "
        f"FROM shifts s {where}",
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
    on = v.parse_date(as_of, "as_of") if as_of else v.utc_now().date()
    within_days = v.require_int(within_days, "within_days", minimum=0, maximum=3650)
    horizon = (on + timedelta(days=within_days)).isoformat()
    rows, total = rc.paged_rows(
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
        limit=limit,
        offset=offset,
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
