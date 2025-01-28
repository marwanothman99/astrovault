"""Grant budget lines: one allocation per category, capped in total.

Lines may sum to at most the award total: the sum is re-read inside
the write transaction on every add/adjust, so concurrent budget
writes cannot jointly over-allocate, and the refusal names the
remaining unallocated cents. The overhead line is auto-checked
against the grant's overhead rate (charged on the total award, see
``grants.overhead_expected_cents``): any other figure is a typed
refusal naming the expected cents. A line may never be adjusted
below what approved/reimbursed expenditures already count against
its category.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import BUDGET_CATEGORIES
from astrovault.errors import conflict, missing
from astrovault.grants import MAX_TOTAL_CENTS, budget_totals, fetch_live_grant, overhead_expected_cents
from astrovault.registry_shapes import child_lister
from astrovault.store import Row, Store


def counted_spent_cents(store: Store, grant_code: str, category: str) -> int:
    """Approved+reimbursed cents counted against one category cap."""
    row = store.query_one(
        "SELECT COALESCE(SUM(amount_cents), 0) AS total FROM expenditures "
        "WHERE grant_code = ? AND category = ? "
        "AND status IN ('approved', 'reimbursed')",
        (grant_code, category),
    )
    return int(row["total"]) if row else 0


def _check_budget_write(
    store: Store, grant: Row, category: str, allocated_cents: int, *, replacing: int
) -> None:
    """Over-allocation and overhead checks, re-read inside the transaction."""
    if category == "overhead":
        expected = overhead_expected_cents(grant)
        if allocated_cents != expected:
            raise conflict(
                "overhead_mismatch",
                f"overhead line for grant {grant['code']} must equal "
                f"{grant['overhead_bps']} bps of the total award: "
                f"{expected} cents, not {allocated_cents}",
            )
    totals = budget_totals(store, str(grant["code"]))
    new_total = int(totals["allocated_cents"]) - replacing + allocated_cents
    total = int(grant["total_amount_cents"])
    if new_total > total:
        remaining = total - (int(totals["allocated_cents"]) - replacing)
        raise conflict(
            "budget_over_allocated",
            f"allocating {allocated_cents} cents to {category} would bring grant "
            f"{grant['code']} budget lines to {new_total} cents, over its total "
            f"{total} cents ({remaining} cents unallocated)",
        )


def _budget_values(
    category: str, allocated: str | int | None, allocated_cents: int | None
) -> tuple[str, int]:
    return (
        v.require_choice(category, BUDGET_CATEGORIES, "category"),
        v.parse_exact_bounded(
            allocated,
            allocated_cents,
            v.parse_money_cents,
            "allocated",
            minimum=0,
            maximum=MAX_TOTAL_CENTS,
        ),
    )


def add_budget_line(
    store: Store,
    *,
    actor: str,
    grant_code: str,
    category: str,
    allocated: str | int | None = None,
    allocated_cents: int | None = None,
    notes: str = "",
) -> Row:
    actor = v.require_actor(actor)
    grant_code = v.require_code(grant_code, "grant_code")
    category, cents = _budget_values(category, allocated, allocated_cents)
    notes = v.optional_text(notes, "notes")
    with store.transaction():
        grant = fetch_live_grant(store, grant_code)
        existing = store.query_one(
            "SELECT id FROM grant_budget_lines WHERE grant_code = ? AND category = ?",
            (grant_code, category),
        )
        if existing is not None:
            raise conflict(
                "budget_line_exists",
                f"grant {grant_code} already has a {category} budget line; "
                "adjust it instead of adding another",
            )
        _check_budget_write(store, grant, category, cents, replacing=0)
        line_id = rc.insert_row(
            store,
            "grant_budget_lines",
            {
                "grant_code": grant_code,
                "category": category,
                "allocated_cents": cents,
                "notes": notes,
            },
        )
        store.audit_action(
            actor,
            "grant.budget_add",
            grant_code,
            category=category,
            allocated_cents=cents,
        )
        return rc.fetch_by_id(store, "grant_budget_lines", line_id, "budget_line")


def adjust_budget_line(
    store: Store,
    *,
    actor: str,
    grant_code: str,
    category: str,
    allocated: str | int | None = None,
    allocated_cents: int | None = None,
) -> Row:
    actor = v.require_actor(actor)
    grant_code = v.require_code(grant_code, "grant_code")
    category, cents = _budget_values(category, allocated, allocated_cents)
    with store.transaction():
        grant = fetch_live_grant(store, grant_code)
        line = store.query_one(
            "SELECT * FROM grant_budget_lines WHERE grant_code = ? AND category = ?",
            (grant_code, category),
        )
        if line is None:
            raise missing(
                "budget_line_not_found",
                f"grant {grant_code} has no {category} budget line to adjust",
            )
        counted = counted_spent_cents(store, grant_code, category)
        if cents < counted:
            raise conflict(
                "budget_below_spent",
                f"grant {grant_code} {category} already counts {counted} cents "
                f"spent; the line cannot be adjusted to {cents} cents",
            )
        _check_budget_write(store, grant, category, cents, replacing=int(line["allocated_cents"]))
        rc.update_row(store, "grant_budget_lines", int(line["id"]), allocated_cents=cents)
        store.audit_action(
            actor,
            "grant.budget_adjust",
            grant_code,
            category=category,
            **{"from": line["allocated_cents"]},
            to=cents,
        )
        return rc.fetch_by_id(store, "grant_budget_lines", int(line["id"]), "budget_line")


list_budget_lines = child_lister(
    "grant_budget_lines",
    "category, id",
    (("grant_code", None), ("category", BUDGET_CATEGORIES)),
    parent=("grant_code", "grants", "grant"),
)
