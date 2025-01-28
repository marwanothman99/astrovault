"""Grant burn-rate reporting with a linear exhaustion projection.

Per budget category and for the grant as a whole: allocated, counted
spent (approved + reimbursed), pending recorded cents, remaining, and
spent basis points of the allocation (integer floor; 0 when nothing
is allocated). Time is exact calendar arithmetic: a whole month
elapses on the same day-of-month as ``starts_on``; the period's total
months count to the day after ``ends_on`` (so 2027-01-01..2027-12-31
is exactly 12), elapsed months clamp to ``[0, total]``, and remaining
months are the difference.

Projected exhaustion is linear in days, integer arithmetic only:
with ``elapsed_days = clamp((as_of - starts_on).days, 0, period
days)`` and counted spent ``S`` over those days, the remaining
``R`` cents last ``ceil(R * elapsed_days / S)`` further days, so
``projected_exhaustion_on = as_of + that many days``. No projection
is offered before the period starts or while nothing is spent
(``null``); an already-exhausted line projects to ``as_of`` itself.
A category (or the grant) is at over-budget risk when its projection
falls before ``ends_on`` — spending at the current rate runs out
before the period does — or when counted spent already exceeds the
allocation. The report's ``at_risk`` flag drives the CLI exit code:
1 while any line or the grant total is at risk, payload in full.
"""

from __future__ import annotations

from datetime import date, timedelta

from astrovault import validation as v
from astrovault.grants import enrich_grant
from astrovault.store import Row, Store


def whole_months(start: date, end: date) -> int:
    """Whole calendar months from ``start`` to ``end`` (0 if reversed).

    A month completes on the same day-of-month it began: Jan 15 to
    Feb 14 is 0, Jan 15 to Feb 15 is 1.
    """
    if end < start:
        return 0
    months = (end.year - start.year) * 12 + end.month - start.month
    if end.day < start.day:
        months -= 1
    return max(months, 0)


def _projection(
    *, as_of: date, starts: date, ends: date, allocated: int, spent: int
) -> tuple[str | None, bool]:
    """(projected exhaustion date, at-risk) for one line or total."""
    if spent > allocated:
        return as_of.isoformat(), True
    period_days = (ends - starts).days + 1
    elapsed_days = min(max((as_of - starts).days, 0), period_days)
    if spent == 0 or elapsed_days == 0:
        return None, False
    remaining = allocated - spent
    if remaining == 0:
        return as_of.isoformat(), as_of < ends
    days_left = -(-remaining * elapsed_days // spent)  # ceil, exact
    projected = as_of + timedelta(days=days_left)
    return projected.isoformat(), projected < ends


def _line(
    category: str,
    allocated: int,
    spent: int,
    pending: int,
    *,
    as_of: date,
    starts: date,
    ends: date,
) -> Row:
    projected, at_risk = _projection(
        as_of=as_of, starts=starts, ends=ends, allocated=allocated, spent=spent
    )
    return {
        "category": category,
        "allocated_cents": allocated,
        "spent_cents": spent,
        "pending_cents": pending,
        "remaining_cents": allocated - spent,
        "spent_bps": spent * 10_000 // allocated if allocated else 0,
        "projected_exhaustion_on": projected,
        "at_risk": at_risk,
    }


def burn_rate_report(store: Store, code: str, *, as_of: str | None = None) -> Row:
    """Burn rate per category plus grant totals, as of a date (default today)."""
    grant = enrich_grant(store, store.fetch("grants", v.require_code(code), "grant"))
    moment = v.parse_date(as_of, "as_of") if as_of else v.utc_now().date()
    starts = v.parse_date(str(grant["starts_on"]), "starts_on")
    ends = v.parse_date(str(grant["ends_on"]), "ends_on")
    total_months = max(whole_months(starts, ends + timedelta(days=1)), 1)
    elapsed_months = min(whole_months(starts, moment), total_months)
    rows = store.query(
        "SELECT b.category AS category, b.allocated_cents AS allocated_cents, "
        "COALESCE(SUM(CASE WHEN e.status IN ('approved', 'reimbursed') "
        "THEN e.amount_cents END), 0) AS spent_cents, "
        "COALESCE(SUM(CASE WHEN e.status = 'recorded' "
        "THEN e.amount_cents END), 0) AS pending_cents "
        "FROM grant_budget_lines b LEFT JOIN expenditures e "
        "ON e.grant_code = b.grant_code AND e.category = b.category "
        "WHERE b.grant_code = ? GROUP BY b.category, b.allocated_cents "
        "ORDER BY b.category",
        (grant["code"],),
    )
    categories = [
        _line(
            str(row["category"]),
            int(row["allocated_cents"]),
            int(row["spent_cents"]),
            int(row["pending_cents"]),
            as_of=moment,
            starts=starts,
            ends=ends,
        )
        for row in rows
    ]
    totals = _line(
        "total",
        sum(int(line["allocated_cents"]) for line in categories),
        sum(int(line["spent_cents"]) for line in categories),
        sum(int(line["pending_cents"]) for line in categories),
        as_of=moment,
        starts=starts,
        ends=ends,
    )
    return {
        "grant_code": grant["code"],
        "status": grant["status"],
        "as_of": moment.isoformat(),
        "starts_on": grant["starts_on"],
        "ends_on": grant["ends_on"],
        "total_amount_cents": grant["total_amount_cents"],
        "unallocated_cents": grant["unallocated_cents"],
        "overhead_expected_cents": grant["overhead_expected_cents"],
        "overhead_allocated_cents": grant["overhead_allocated_cents"],
        "overhead_ok": grant["overhead_ok"],
        "months_total": total_months,
        "months_elapsed": elapsed_months,
        "months_remaining": total_months - elapsed_months,
        "time_elapsed_bps": elapsed_months * 10_000 // total_months,
        "categories": categories,
        "totals": totals,
        "at_risk": bool(totals["at_risk"]) or any(line["at_risk"] for line in categories),
    }
