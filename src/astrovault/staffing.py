"""Site staffing requirements and coverage reporting.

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
