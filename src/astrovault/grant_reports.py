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
allocation. The report also carries the reporting schedule implied by the
grant's cadence (see :func:`reporting_schedule`). Its ``at_risk``
flag drives the CLI exit code:
1 while any line or the grant total is at risk, payload in full.
"""

from __future__ import annotations

from datetime import date, timedelta

from astrovault.grants import enrich_grant
from astrovault.store import Row, Store
from astrovault.validation_dates import add_months, parse_date, utc_now
from astrovault.validation_numbers import share_bps
from astrovault.validation_text import require_code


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
        "spent_bps": share_bps(spent, allocated),
        "projected_exhaustion_on": projected,
        "at_risk": at_risk,
    }


def burn_rate_report(store: Store, code: str, *, as_of: str | None = None) -> Row:
    """Burn rate per category plus grant totals, as of a date (default today)."""
    grant = enrich_grant(store, store.fetch("grants", require_code(code), "grant"))
    moment = parse_date(as_of, "as_of") if as_of else utc_now().date()
    starts = parse_date(str(grant["starts_on"]), "starts_on")
    ends = parse_date(str(grant["ends_on"]), "ends_on")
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
        "period_days": (ends - starts).days + 1,
        "elapsed_days": min(max((moment - starts).days, 0), (ends - starts).days + 1),
        "months_total": total_months,
        "months_elapsed": elapsed_months,
        "months_remaining": total_months - elapsed_months,
        "time_elapsed_bps": share_bps(elapsed_months, total_months),
        "categories": categories,
        "totals": totals,
        "at_risk": bool(totals["at_risk"]) or any(line["at_risk"] for line in categories),
        "reporting": reporting_schedule(grant, moment),
    }


def reporting_schedule(grant: Row, as_of: date) -> Row:
    """Report due dates implied by the grant's reporting cadence.

    A report falls due every ``reporting_cadence_months`` whole
    calendar months after ``starts_on`` (day clamped by
    ``validation_dates.add_months``), with a final report on ``ends_on``
    when the cadence grid does not land there. ``reports_due`` counts
    due dates on or before ``as_of``; ``next_report_due_on`` is the
    first due date after it, or ``None`` once the final report date
    has passed.
    """
    starts = parse_date(str(grant["starts_on"]), "starts_on")
    ends = parse_date(str(grant["ends_on"]), "ends_on")
    cadence = int(grant["reporting_cadence_months"])
    due_dates: list[date] = []
    step = cadence
    while True:
        due = add_months(starts, step)
        if due >= ends:
            break
        due_dates.append(due)
        step += cadence
    due_dates.append(ends)
    due_so_far = [day for day in due_dates if day <= as_of]
    upcoming = [day for day in due_dates if day > as_of]
    return {
        "reporting_cadence_months": cadence,
        "report_due_dates": [day.isoformat() for day in due_dates],
        "reports_due": len(due_so_far),
        "reports_total": len(due_dates),
        "next_report_due_on": upcoming[0].isoformat() if upcoming else None,
        "final_report_due_on": ends.isoformat(),
    }


def forecast_report(store: Store, *, code: str, as_of: str | None = None) -> Row:
    """Projected final spend per category at the current burn rate.

    Linear extrapolation with integer arithmetic: for a category with
    counted spend ``S`` after ``E`` elapsed days of a ``P``-day
    period, the projected final is ``ceil(S * P / E)`` (no projection
    before day one or with nothing spent: the projection is then the
    spend itself). ``variance_cents`` is allocated minus projected,
    so a negative variance is a forecast overrun; ``overrun_count``
    drives the CLI exit code. Pending recorded spending is reported
    alongside but never projected, since it may be rejected.
    """
    burn = burn_rate_report(store, code=code, as_of=as_of)
    period_days = int(burn["period_days"])
    elapsed_days = int(burn["elapsed_days"])
    categories: list[Row] = []
    for line in burn["categories"]:
        spent = int(line["spent_cents"])
        projected = -(-spent * period_days // elapsed_days) if spent and elapsed_days else spent
        allocated = int(line["allocated_cents"])
        categories.append(
            {
                "category": line["category"],
                "allocated_cents": allocated,
                "spent_cents": spent,
                "pending_cents": line["pending_cents"],
                "projected_final_cents": projected,
                "variance_cents": allocated - projected,
                "projected_bps": share_bps(projected, allocated),
                "forecast_overrun": projected > allocated,
            }
        )
    projected_total = sum(int(line["projected_final_cents"]) for line in categories)
    allocated_total = int(burn["totals"]["allocated_cents"])
    return {
        "grant_code": burn["grant_code"],
        "as_of": burn["as_of"],
        "period_days": period_days,
        "elapsed_days": elapsed_days,
        "categories": categories,
        "allocated_cents": allocated_total,
        "spent_cents": burn["totals"]["spent_cents"],
        "pending_cents": burn["totals"]["pending_cents"],
        "projected_final_cents": projected_total,
        "variance_cents": allocated_total - projected_total,
        "overrun_count": sum(1 for line in categories if line["forecast_overrun"]),
    }
