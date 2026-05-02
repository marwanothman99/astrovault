"""Portfolio-level grant reporting across the whole award book.

``portfolio_summary`` answers the funder-review questions in a few
set-based grouped queries: grants and award cents by status, award
and counted-spent cents by funding source, budget allocated/spent/
pending/remaining across live (draft and active) grants, milestones
overdue as of a date, and the next reporting due dates among active
grants. Counted spent is approved + reimbursed, pending is recorded,
exactly as in the per-grant burn-rate report; rejected spending
counts nowhere. ``expenditure_summary`` breaks one grant's spending
down by category and status and lists its largest payees, so a
reviewer can see where the money went without paging raw records.
"""

from __future__ import annotations

from datetime import date

from astrovault.funding_sources import funding_summary
from astrovault.grant_reports import reporting_schedule
from astrovault.registry_list import paged_table
from astrovault.store import Row, Store
from astrovault.validation_dates import parse_as_of_date, parse_date
from astrovault.validation_numbers import require_int
from astrovault.validation_text import optional_code, require_code


def _by_status(store: Store) -> list[Row]:
    return store.query(
        "SELECT status, COUNT(*) AS grant_count, "
        "SUM(total_amount_cents) AS total_amount_cents "
        "FROM grants GROUP BY status ORDER BY status"
    )


def _by_source(store: Store) -> list[Row]:
    """Per-source award/spent totals, from the funding summary query."""
    return [
        {
            "source_code": row["code"],
            "source_kind": row["kind"],
            "grant_count": row["grant_count"],
            "total_amount_cents": row["award_cents"],
            "spent_cents": row["spent_cents"],
            "pending_cents": row["pending_cents"],
        }
        for row in funding_summary(store)["sources"]
    ]


def _live_budget(store: Store) -> Row:
    row = store.query_one(
        "SELECT "
        "(SELECT COALESCE(SUM(total_amount_cents), 0) FROM grants "
        "WHERE status IN ('draft', 'active')) AS award_cents, "
        "(SELECT COALESCE(SUM(b.allocated_cents), 0) FROM grant_budget_lines b "
        "JOIN grants g ON g.code = b.grant_code "
        "WHERE g.status IN ('draft', 'active')) AS allocated_cents, "
        "(SELECT COALESCE(SUM(e.amount_cents), 0) FROM expenditures e "
        "JOIN grants g ON g.code = e.grant_code "
        "WHERE g.status IN ('draft', 'active') "
        "AND e.status IN ('approved', 'reimbursed')) AS spent_cents, "
        "(SELECT COALESCE(SUM(e.amount_cents), 0) FROM expenditures e "
        "JOIN grants g ON g.code = e.grant_code "
        "WHERE g.status IN ('draft', 'active') "
        "AND e.status = 'recorded') AS pending_cents"
    )
    assert row is not None  # noqa: S101 - aggregate always returns one row
    row["unallocated_cents"] = int(row["award_cents"]) - int(row["allocated_cents"])
    row["remaining_cents"] = int(row["allocated_cents"]) - int(row["spent_cents"])
    return row


def _overdue_milestones(store: Store, as_of: str) -> list[Row]:
    return store.query(
        "SELECT grant_code, COUNT(*) AS overdue_count, MIN(due_on) AS oldest_due_on "
        "FROM grant_milestones WHERE status IN ('pending', 'submitted') "
        "AND due_on < ? GROUP BY grant_code ORDER BY oldest_due_on, grant_code",
        (as_of,),
    )


def _next_reports(store: Store, as_of: date) -> list[Row]:
    upcoming: list[Row] = []
    for grant in store.query("SELECT * FROM grants WHERE status = 'active' ORDER BY code"):
        schedule = reporting_schedule(grant, as_of)
        if schedule["next_report_due_on"] is not None:
            upcoming.append(
                {
                    "grant_code": grant["code"],
                    "next_report_due_on": schedule["next_report_due_on"],
                    "reports_due": schedule["reports_due"],
                    "reports_total": schedule["reports_total"],
                }
            )
    upcoming.sort(key=lambda entry: (str(entry["next_report_due_on"]), str(entry["grant_code"])))
    return upcoming


def portfolio_summary(store: Store, *, as_of: str | None = None) -> Row:
    """The whole grant book at a glance, as of a date (default today)."""
    moment = parse_as_of_date(as_of)
    by_status = _by_status(store)
    overdue = _overdue_milestones(store, moment.isoformat())
    return {
        "as_of": moment.isoformat(),
        "grant_count": sum(int(row["grant_count"]) for row in by_status),
        "by_status": by_status,
        "by_source": _by_source(store),
        "live_budget": _live_budget(store),
        "overdue_milestones": overdue,
        "overdue_milestone_count": sum(int(row["overdue_count"]) for row in overdue),
        "next_reports": _next_reports(store, moment),
    }


def expenditure_summary(store: Store, grant_code: str, *, payee_limit: int = 10) -> Row:
    """One grant's spending by category/status plus its largest payees."""
    grant_code = require_code(grant_code, "grant_code")
    store.fetch("grants", grant_code, "grant")
    payee_limit = require_int(payee_limit, "payee_limit", minimum=1, maximum=100)
    by_category = store.query(
        "SELECT category, "
        "COALESCE(SUM(CASE WHEN status IN ('approved', 'reimbursed') "
        "THEN amount_cents END), 0) AS spent_cents, "
        "COALESCE(SUM(CASE WHEN status = 'recorded' "
        "THEN amount_cents END), 0) AS pending_cents, "
        "COALESCE(SUM(CASE WHEN status = 'rejected' "
        "THEN amount_cents END), 0) AS rejected_cents, "
        "COUNT(*) AS expenditure_count "
        "FROM expenditures WHERE grant_code = ? "
        "GROUP BY category ORDER BY category",
        (grant_code,),
    )
    by_payee = store.query(
        "SELECT payee, SUM(amount_cents) AS spent_cents, COUNT(*) AS expenditure_count "
        "FROM expenditures WHERE grant_code = ? "
        "AND status IN ('approved', 'reimbursed') "
        "GROUP BY payee ORDER BY spent_cents DESC, payee LIMIT ?",
        (grant_code, payee_limit),
    )
    return {
        "grant_code": grant_code,
        "by_category": by_category,
        "by_payee": by_payee,
        "spent_cents": sum(int(row["spent_cents"]) for row in by_category),
        "pending_cents": sum(int(row["pending_cents"]) for row in by_category),
        "rejected_cents": sum(int(row["rejected_cents"]) for row in by_category),
    }


def pending_expenditures(
    store: Store,
    *,
    as_of: str | None = None,
    grant_code: str | None = None,
    older_than_days: int = 30,
    limit: int = 100,
    offset: int = 0,
) -> Row:
    """Recorded expenditures awaiting a decision, aged in whole days.

    Age counts from the recording date (the audit-stamped
    ``created_at`` date) to ``as_of``; ``stale_count`` is how many
    pending items are older than ``older_than_days`` and drives the
    CLI exit code, so a finance queue that stops moving is visible
    to monitoring. Oldest first.
    """
    moment = parse_as_of_date(as_of)
    grant_code = optional_code(grant_code, "grant_code")
    if grant_code is not None:
        store.fetch("grants", grant_code, "grant")
    older_than_days = require_int(older_than_days, "older_than_days", minimum=0, maximum=3650)
    rows, total = paged_table(
        store,
        "expenditures",
        where=(
            "WHERE status = 'recorded' " "AND (:grant_code IS NULL OR grant_code = :grant_code)"
        ),
        params={"grant_code": grant_code},
        order_by="created_at, code",
        page=(limit, offset),
    )
    aged: list[Row] = []
    for row in rows:
        recorded_on = parse_date(str(row["created_at"])[:10], "created_at")
        age_days = (moment - recorded_on).days
        aged.append({**row, "age_days": age_days, "stale": age_days > older_than_days})
    stale = store.query_one(
        "SELECT COUNT(*) AS n FROM expenditures WHERE status = 'recorded' "
        "AND (:grant_code IS NULL OR grant_code = :grant_code) "
        "AND date(created_at) < date(:as_of, :modifier)",
        {
            "grant_code": grant_code,
            "as_of": moment.isoformat(),
            "modifier": f"-{older_than_days} days",
        },
    )
    return {
        "as_of": moment.isoformat(),
        "grant_code": grant_code,
        "older_than_days": older_than_days,
        "pending_count": total,
        "pending_cents": _pending_cents(store, grant_code),
        "stale_count": int(stale["n"]) if stale else 0,
        "expenditures": aged,
    }


def _pending_cents(store: Store, grant_code: str | None) -> int:
    """Total recorded-but-undecided cents, across every page."""
    row = store.query_one(
        "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM expenditures "
        "WHERE status = 'recorded' "
        "AND (:grant_code IS NULL OR grant_code = :grant_code)",
        {"grant_code": grant_code},
    )
    return int(row["total"]) if row else 0
