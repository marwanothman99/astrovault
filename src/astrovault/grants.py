"""Grants and their category budget lines.

A grant is an award from one funding source to a principal
investigator at an institution, for an exact integer-cent total over
an inclusive date period, with an overhead rate in basis points and a
reporting cadence in whole months. The PI must belong to the grant
institution at creation, and the source must be active.

The budget itself (one line per category, capped at the total, the
overhead line auto-checked against the rate) lives in
``grant_budget``; grant reads report allocated/unallocated totals
plus the overhead expectation, so the check is visible even before
an overhead line exists. Completing a grant requires every milestone
accepted; an operator may override with a stated reason, which is
stored on the grant and audited with the count of milestones left
unaccepted.
"""

from __future__ import annotations

import json

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault.errors import conflict, refuse, state
from astrovault.registry_list import Page
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.registry_status import check_transition
from astrovault.registry_write import coded_values, update_row
from astrovault.store import Row, Store
from astrovault.validation_dates import parse_date, parse_date_window
from astrovault.vocab_funding_releases import GRANT_LIVE_STATUSES, GRANT_STATUSES, GRANT_TRANSITIONS

MAX_TOTAL_CENTS = 10**14
MAX_REPORTING_CADENCE_MONTHS = 60


_OVERHEAD_SUM = (
    "COALESCE(SUM(CASE WHEN category = 'overhead' THEN allocated_cents END), 0) "
    "AS overhead_allocated_cents"
)


def overhead_expected_cents(grant: Row) -> int:
    """Overhead charged on the total award, round-half-even to cents."""
    return vn.tax_cents(int(grant["total_amount_cents"]), int(grant["overhead_bps"]))


def budget_totals(store: Store, grant_code: str) -> Row:
    """Allocated/unallocated/overhead figures for one grant, set-based."""
    row = store.query_one(
        "SELECT COALESCE(SUM(allocated_cents), 0) AS allocated_cents, "
        + _OVERHEAD_SUM
        + ", COUNT(*) AS budget_line_count "
        "FROM grant_budget_lines WHERE grant_code = ?",
        (grant_code,),
    )
    assert row is not None  # noqa: S101 - aggregate always returns one row
    return row


def enrich_grant(
    store: Store, row: Row, totals: Row | None = None, counts: Row | None = None
) -> Row:
    if totals is None:
        totals = budget_totals(store, str(row["code"]))
    allocated = int(totals["allocated_cents"])
    row["allocated_cents"] = allocated
    row["unallocated_cents"] = int(row["total_amount_cents"]) - allocated
    row["budget_line_count"] = int(totals["budget_line_count"])
    row["overhead_expected_cents"] = overhead_expected_cents(row)
    row["overhead_allocated_cents"] = int(totals["overhead_allocated_cents"])
    row["overhead_ok"] = row["overhead_allocated_cents"] == row["overhead_expected_cents"]
    row["total_amount"] = vn.format_money(int(row["total_amount_cents"]))
    starts = parse_date(str(row["starts_on"]), "starts_on")
    ends = parse_date(str(row["ends_on"]), "ends_on")
    row["period_days"] = (ends - starts).days + 1
    if counts is None:
        counts = _grant_counts(store, str(row["code"]))
    row.update({k: val for k, val in counts.items() if k != "grant_code"})
    return row


def _grant_counts(store: Store, code: str) -> Row:
    """Milestone and pending-expenditure counts for one grant."""
    counts = store.query_one(
        "SELECT "
        "(SELECT COUNT(*) FROM grant_milestones WHERE grant_code = :code) "
        "AS milestone_count, "
        "(SELECT COUNT(*) FROM grant_milestones WHERE grant_code = :code "
        "AND status = 'accepted') AS milestones_accepted, "
        "(SELECT COUNT(*) FROM grant_milestones WHERE grant_code = :code "
        "AND status IN ('pending', 'submitted') AND due_on < date('now')) "
        "AS milestones_overdue, "
        "(SELECT COUNT(*) FROM expenditures WHERE grant_code = :code "
        "AND status = 'recorded') AS pending_expenditures",
        {"code": code},
    )
    assert counts is not None  # noqa: S101 - aggregate always returns one row
    return counts


_insert = inserter("grants", "grant")


def create_grant(
    store: Store,
    *,
    actor: str,
    code: str,
    source_code: str,
    title: str,
    pi_code: str,
    institution_code: str,
    starts_on: str,
    ends_on: str,
    total_amount: str | int | None = None,
    total_amount_cents: int | None = None,
    overhead_bps: int = 0,
    reporting_cadence_months: int = 12,
    notes: str = "",
) -> Row:
    actor, code = vt.require_actor_code(actor, code)
    source_code, pi_code, institution_code = vt.require_codes(
        source_code=source_code,
        pi_code=pi_code,
        institution_code=institution_code,
    )
    starts, ends = parse_date_window(starts_on, ends_on)
    values = coded_values(
        code,
        status="draft",
        source_code=source_code,
        title=vt.require_text(title, "title"),
        pi_code=pi_code,
        institution_code=institution_code,
        total_amount_cents=vn.parse_exact_bounded(
            total_amount,
            total_amount_cents,
            vn.parse_money_cents,
            "total_amount",
            minimum=1,
            maximum=MAX_TOTAL_CENTS,
        ),
        starts_on=starts.isoformat(),
        ends_on=ends.isoformat(),
        overhead_bps=vn.require_int(overhead_bps, "overhead_bps", minimum=0, maximum=10_000),
        reporting_cadence_months=vn.require_int(
            reporting_cadence_months,
            "reporting_cadence_months",
            minimum=1,
            maximum=MAX_REPORTING_CADENCE_MONTHS,
        ),
        notes=vt.optional_text(notes, "notes"),
    )
    with store.transaction():
        source = store.fetch("funding_sources", source_code, "funding_source")
        if source["status"] != "active":
            raise state(
                "funding_source_closed",
                f"funding source {source_code} is closed; it takes no new grants",
            )
        store.fetch("institutions", institution_code, "institution")
        pi = store.fetch("investigators", pi_code, "investigator")
        if pi["status"] != "active":
            raise conflict("pi_not_active", f"principal investigator {pi_code} is {pi['status']}")
        if pi["institution_code"] != institution_code:
            raise conflict(
                "grant_pi_institution_mismatch",
                f"investigator {pi_code} belongs to institution "
                f"{pi['institution_code']}, not {institution_code}",
            )
        row = _insert(
            store,
            values,
            actor,
            source=source_code,
            pi=pi_code,
            institution=institution_code,
            total_amount_cents=values["total_amount_cents"],
        )
        return enrich_grant(store, row)


def get_grant(store: Store, code: str) -> Row:
    return enrich_grant(store, store.fetch("grants", vt.require_code(code), "grant"))


_get, _list, _set_status = entity_shapes(
    "grants",
    "grant",
    GRANT_STATUSES,
    GRANT_TRANSITIONS,
    ("code", "title", "notes"),
    filters=(
        ("source_code", None),
        ("pi_code", None),
        ("institution_code", None),
    ),
    parent=("source_code", "funding_sources", "funding_source"),
)


def list_grants(store: Store, page: Page | None = None, **given: object) -> tuple[list[Row], int]:
    rows, total = _list(store, page, **given)
    if not rows:
        return rows, total
    # Two grouped queries enrich the whole page; never a query per grant.
    codes = tuple(str(row["code"]) for row in rows)
    totals = {
        str(row["grant_code"]): row
        for row in store.query(
            "SELECT grant_code, SUM(allocated_cents) AS allocated_cents, "
            "COALESCE(SUM(CASE WHEN category = 'overhead' "
            "THEN allocated_cents END), 0) AS overhead_allocated_cents, "
            "COUNT(*) AS budget_line_count FROM grant_budget_lines "
            "WHERE grant_code IN (SELECT value FROM json_each(?)) "
            "GROUP BY grant_code",
            (json.dumps(list(codes)),),
        )
    }
    counts = {
        str(row["grant_code"]): row
        for row in store.query(
            "SELECT g.code AS grant_code, "
            "(SELECT COUNT(*) FROM grant_milestones m WHERE m.grant_code = g.code) "
            "AS milestone_count, "
            "(SELECT COUNT(*) FROM grant_milestones m WHERE m.grant_code = g.code "
            "AND m.status = 'accepted') AS milestones_accepted, "
            "(SELECT COUNT(*) FROM grant_milestones m WHERE m.grant_code = g.code "
            "AND m.status IN ('pending', 'submitted') AND m.due_on < date('now')) "
            "AS milestones_overdue, "
            "(SELECT COUNT(*) FROM expenditures e WHERE e.grant_code = g.code "
            "AND e.status = 'recorded') AS pending_expenditures "
            "FROM grants g WHERE g.code IN (SELECT value FROM json_each(?))",
            (json.dumps(list(codes)),),
        )
    }
    empty_totals: Row = {
        "allocated_cents": 0,
        "overhead_allocated_cents": 0,
        "budget_line_count": 0,
    }
    enriched = [
        enrich_grant(
            store,
            row,
            totals.get(str(row["code"]), empty_totals),
            counts[str(row["code"])],
        )
        for row in rows
    ]
    return enriched, total


def set_grant_status(
    store: Store, *, actor: str, code: str, status: str, override_reason: str = ""
) -> Row:
    """Lifecycle change; completion is gated on accepted milestones.

    Activating requires at least one budget line, so an active grant
    always has a budget to spend against. Completing with milestones
    still unaccepted needs ``override_reason``; the reason and the
    unaccepted count are stored/audited, never silently waived.
    """
    actor, code = vt.require_actor_code(actor, code)
    status = vt.require_choice(status, GRANT_STATUSES, "status")
    override_reason = vt.optional_text(override_reason, "override_reason")
    with store.transaction():
        grant = store.fetch("grants", code, "grant")
        check_transition(str(grant["status"]), status, GRANT_TRANSITIONS, "grant")
        detail: dict[str, object] = {"from": grant["status"], "to": status}
        values: dict[str, object] = {"status": status}
        if status == "active":
            totals = budget_totals(store, code)
            if int(totals["budget_line_count"]) == 0:
                raise state(
                    "grant_without_budget",
                    f"grant {code} has no budget lines; add a budget before activating it",
                )
        if status == "completed":
            row = store.query_one(
                "SELECT COUNT(*) AS n FROM grant_milestones "
                "WHERE grant_code = ? AND status != 'accepted'",
                (code,),
            )
            unaccepted = int(row["n"]) if row else 0
            detail["unaccepted_milestones"] = unaccepted
            if unaccepted and not override_reason:
                raise state(
                    "grant_milestones_unaccepted",
                    f"grant {code} has {unaccepted} milestone(s) not accepted; "
                    "accept them or complete with an override reason",
                )
            if unaccepted:
                values["completion_override_reason"] = override_reason
                detail["override_reason"] = override_reason
        elif override_reason:
            raise refuse(
                "override_reason_not_applicable",
                "an override reason applies only to completing a grant",
            )
        update_row(store, "grants", code, values)
        store.audit_action(actor, "grant.status", code, detail)
        return enrich_grant(store, store.fetch("grants", code, "grant"))


def fetch_live_grant(store: Store, code: str) -> Row:
    """One grant that may still take budget/expenditure/milestone writes."""
    grant = store.fetch("grants", code, "grant")
    if grant["status"] not in GRANT_LIVE_STATUSES:
        raise state(
            "grant_not_live",
            f"grant {code} is {grant['status']}; it takes no new budget, "
            "expenditure, or milestone records",
        )
    return grant
