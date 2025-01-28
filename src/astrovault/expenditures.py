"""Grant expenditures: recording, segregated approval, reimbursement.

An expenditure is recorded against one grant budget category for an
exact integer-cent amount, a payee, and the date spent. Recording
requires an active grant with a budget line for the category, and
``spent_on`` inside the grant period; spending outside the period is
refused unless an override reason is stated, which is stored on the
record and audited.

Approval and rejection are segregated: the deciding actor must
differ from ``recorded_by``. Only approved and reimbursed amounts
count against the category allocation; recorded-but-undecided
spending is pending and reported separately (see ``grant_reports``).
The cap is enforced at approval, re-read inside the write
transaction: approving beyond the category's remaining allocation is
a typed refusal naming the remaining cents, so competing pending
expenditures are decided first-come-first-served and can never
jointly overrun the line. Reimbursement moves an approved
expenditure to ``reimbursed`` without changing the counted total.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import (
    BUDGET_CATEGORIES,
    EXPENDITURE_STATUSES,
    EXPENDITURE_TRANSITIONS,
)
from astrovault.errors import conflict, missing, refuse, state
from astrovault.grant_budget import counted_spent_cents
from astrovault.grants import MAX_TOTAL_CENTS
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.store import Row, Store

_insert = inserter("expenditures", "expenditure")


def create_expenditure(
    store: Store,
    *,
    actor: str,
    code: str,
    grant_code: str,
    category: str,
    spent_on: str,
    payee: str,
    description: str,
    amount: str | int | None = None,
    amount_cents: int | None = None,
    period_override_reason: str = "",
    notes: str = "",
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    grant_code = v.require_code(grant_code, "grant_code")
    spent = v.parse_date(spent_on, "spent_on")
    override = v.optional_text(period_override_reason, "period_override_reason")
    values = rc.coded_values(
        code,
        "recorded",
        grant_code=grant_code,
        category=v.require_choice(category, BUDGET_CATEGORIES, "category"),
        amount_cents=v.parse_exact_bounded(
            amount,
            amount_cents,
            v.parse_money_cents,
            "amount",
            minimum=1,
            maximum=MAX_TOTAL_CENTS,
        ),
        spent_on=spent.isoformat(),
        payee=v.require_text(payee, "payee"),
        description=v.require_text(description, "description"),
        recorded_by=actor,
        period_override_reason=override,
        notes=v.optional_text(notes, "notes"),
    )
    with store.transaction():
        rc.ensure_absent(store, "expenditures", code, "expenditure")
        grant = store.fetch("grants", grant_code, "grant")
        if grant["status"] != "active":
            raise state(
                "grant_not_active",
                f"grant {grant_code} is {grant['status']}; "
                "expenditures are recorded only against active grants",
            )
        line = store.query_one(
            "SELECT id FROM grant_budget_lines WHERE grant_code = ? AND category = ?",
            (grant_code, values["category"]),
        )
        if line is None:
            raise missing(
                "budget_line_not_found",
                f"grant {grant_code} has no {values['category']} budget line; "
                "add one before recording spending against it",
            )
        outside = not str(grant["starts_on"]) <= spent.isoformat() <= str(grant["ends_on"])
        if outside and not override:
            raise conflict(
                "expenditure_outside_period",
                f"spent_on {spent.isoformat()} is outside grant {grant_code} "
                f"period {grant['starts_on']}..{grant['ends_on']}; "
                "state a period override reason to record it anyway",
            )
        return _insert(
            store,
            values,
            actor,
            grant=grant_code,
            category=values["category"],
            amount_cents=values["amount_cents"],
            period_override_reason=override,
        )


get_expenditure, list_expenditures, _set_status = entity_shapes(
    "expenditures",
    "expenditure",
    EXPENDITURE_STATUSES,
    EXPENDITURE_TRANSITIONS,
    ("code", "payee", "description", "notes"),
    filters=(
        ("grant_code", None),
        ("category", BUDGET_CATEGORIES),
    ),
    parent=("grant_code", "grants", "grant"),
)


def _decide(store: Store, *, actor: str, code: str, decision: str, reason: str = "") -> Row:
    actor, code = v.require_actor_code(actor, code)
    reason = v.optional_text(reason, "reason")
    if decision == "rejected":
        reason = v.require_text(reason, "reason")
    elif reason:
        raise refuse("reason_not_applicable", "a reason applies only to rejecting")
    with store.transaction():
        row = store.fetch("expenditures", code, "expenditure")
        rc.check_transition(str(row["status"]), decision, EXPENDITURE_TRANSITIONS, "expenditure")
        v.require_segregated(
            actor,
            row["recorded_by"],
            "expenditure_segregation",
            f"actor {actor} recorded expenditure {code}; "
            "approval/rejection must come from a different actor",
        )
        if decision == "approved":
            grant_code, category = str(row["grant_code"]), str(row["category"])
            line = store.query_one(
                "SELECT allocated_cents FROM grant_budget_lines "
                "WHERE grant_code = ? AND category = ?",
                (grant_code, category),
            )
            allocated = int(line["allocated_cents"]) if line else 0
            counted = counted_spent_cents(store, grant_code, category)
            remaining = allocated - counted
            if int(row["amount_cents"]) > remaining:
                raise conflict(
                    "expenditure_exceeds_allocation",
                    f"approving {row['amount_cents']} cents would exceed grant "
                    f"{grant_code} {category} allocation {allocated} cents "
                    f"({counted} already counted, {remaining} remaining)",
                )
        values: dict[str, object] = {"status": decision, "decided_at": rc.now_text()}
        if decision == "approved":
            values["approved_by"] = actor
        else:
            values["rejection_reason"] = reason
        rc.update_row(store, "expenditures", code, values)
        store.audit_action(
            actor,
            f"expenditure.{decision}",
            code,
            grant=row["grant_code"],
            category=row["category"],
            amount_cents=row["amount_cents"],
            recorded_by=row["recorded_by"],
            reason=reason,
        )
        return store.fetch("expenditures", code, "expenditure")


def approve_expenditure(store: Store, *, actor: str, code: str) -> Row:
    return _decide(store, actor=actor, code=code, decision="approved")


def reject_expenditure(store: Store, *, actor: str, code: str, reason: str) -> Row:
    return _decide(store, actor=actor, code=code, decision="rejected", reason=reason)


def reimburse_expenditure(store: Store, *, actor: str, code: str) -> Row:
    actor, code = v.require_actor_code(actor, code)
    with store.transaction():
        row = store.fetch("expenditures", code, "expenditure")
        rc.check_transition(
            str(row["status"]), "reimbursed", EXPENDITURE_TRANSITIONS, "expenditure"
        )
        rc.update_row(
            store,
            "expenditures",
            code,
            status="reimbursed",
            reimbursed_by=actor,
            reimbursed_at=rc.now_text(),
        )
        store.audit_action(
            actor,
            "expenditure.reimbursed",
            code,
            grant=row["grant_code"],
            amount_cents=row["amount_cents"],
        )
        return store.fetch("expenditures", code, "expenditure")
