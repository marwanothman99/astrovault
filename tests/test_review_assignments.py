"""Review assignments: eligibility, completion link, decline, overdue."""

from astrovault.cycles import set_cycle_status
from astrovault.errors import ConflictError, PermissionDeniedError, StateError, ValidationError
from astrovault.review_assignments import (
    assign_review,
    auto_assign_reviews,
    complete_assignment,
    decline_assignment,
    get_assignment,
    list_assignments,
)
from astrovault.store import Store
from astrovault.tac_panels import remove_panel_member
from tests.conftest import ACTOR, make_proposal, raises_code
from tests.test_proposals import file_review
from tests.test_tac_panels import declare, seed_panel


def assign(store: Store, reviewer: str = "rev-1", proposal: str = "prop-1") -> dict:
    return assign_review(
        store,
        actor=ACTOR,
        panel_code="panel-exo",
        proposal_code=proposal,
        reviewer_code=reviewer,
        due_on="2027-03-01",
    )


def auto(store: Store, **overrides: object) -> dict:
    kwargs: dict[str, object] = {
        "actor": ACTOR,
        "panel_code": "panel-exo",
        "due_on": "2027-03-01",
    }
    kwargs.update(overrides)
    return auto_assign_reviews(store, **kwargs)  # type: ignore[arg-type]


def test_manual_assignment_and_duplicates(tac_store: Store) -> None:
    seed_panel(tac_store)
    row = assign(tac_store)
    assert row["status"] == "assigned" and row["derived_status"] == "assigned"
    assert row["overdue"] is False or row["due_on"] == "2027-03-01"
    with raises_code(ConflictError, "assignment_exists"):
        assign(tac_store)
    with raises_code(ConflictError, "panel_member_missing"):
        assign(tac_store, "co-1")
    rows, total = list_assignments(tac_store, panel_code="panel-exo")
    assert total == 1 and rows[0]["id"] == row["id"]
    assert (
        get_assignment(tac_store, int(row["id"]), as_of="2027-03-02")["derived_status"] == "overdue"
    )
    rows, total = list_assignments(tac_store, status="overdue", as_of="2027-03-02")
    assert total == 1
    rows, total = list_assignments(tac_store, status="overdue", as_of="2027-03-01")
    assert total == 0  # due that day is not yet overdue


def test_assignment_respects_segregation_and_conflicts(tac_store: Store) -> None:
    seed_panel(tac_store)
    with raises_code(PermissionDeniedError, "reviewer_conflict_of_interest"):
        assign(tac_store, "pi-1")
    declare(tac_store, "rev-1", institution_code="astro-inst", reason="same institution as PI")
    with raises_code(PermissionDeniedError, "reviewer_conflict_of_interest"):
        assign(tac_store, "rev-1")
    declare(tac_store, "rev-2", proposal_code="prop-1", reason="competing")
    with raises_code(PermissionDeniedError, "reviewer_conflict_of_interest"):
        assign(tac_store, "rev-2")
    assert assign(tac_store, "rev-3")["reviewer_code"] == "rev-3"


def test_assignment_scope_and_panel_state(tac_store: Store) -> None:
    seed_panel(tac_store, activate=False)
    with raises_code(StateError, "panel_not_active"):
        assign(tac_store)


def test_complete_requires_review_and_links_it(tac_store: Store) -> None:
    seed_panel(tac_store)
    row = assign(tac_store)
    with raises_code(ConflictError, "assignment_review_required"):
        complete_assignment(tac_store, actor=ACTOR, assignment_id=int(row["id"]))
    set_cycle_status(tac_store, actor=ACTOR, code="cycle-2027a", status="review")
    review = file_review(tac_store, "rev-1")
    done = complete_assignment(tac_store, actor=ACTOR, assignment_id=int(row["id"]))
    assert done["status"] == "completed" and done["review_id"] == review["id"]
    with raises_code(StateError, "already_in_state"):
        complete_assignment(tac_store, actor=ACTOR, assignment_id=int(row["id"]))
    with raises_code(ConflictError, "review_exists"):
        assign(tac_store)  # already reviewed: no fresh assignment


def test_decline_requires_reason_and_frees_reassignment(tac_store: Store) -> None:
    seed_panel(tac_store)
    row = assign(tac_store)
    with raises_code(ValidationError, "blank_field"):
        decline_assignment(tac_store, actor=ACTOR, assignment_id=int(row["id"]), reason=" ")
    with raises_code(ConflictError, "panel_member_has_assignments"):
        remove_panel_member(tac_store, actor=ACTOR, code="panel-exo", investigator_code="rev-1")
    declined = decline_assignment(
        tac_store, actor=ACTOR, assignment_id=int(row["id"]), reason="too busy"
    )
    assert declined["status"] == "declined" and declined["decline_reason"] == "too busy"
    again = assign(tac_store)
    assert again["id"] != row["id"] and again["status"] == "assigned"
    rows, total = list_assignments(tac_store, proposal_code="prop-1", status="declined")
    assert total == 1


def _extra_proposal(store: Store, code: str, category: str = "exoplanets") -> None:
    from astrovault.proposals import submit_proposal

    make_proposal(
        store, code, title=f"Proposal {code}", science_category=category, requested_hours="10"
    )
    submit_proposal(store, actor=ACTOR, code=code)


def test_auto_assign_balances_deterministically(tac_store: Store) -> None:
    seed_panel(tac_store)
    _extra_proposal(tac_store, "prop-2")
    _extra_proposal(tac_store, "prop-3", category="stellar")  # outside panel scope
    result = auto(tac_store)
    # min_reviews=2, eligible members chair-1/rev-1/rev-2/rev-3 (pi-1 blocked).
    assert result["target_reviews"] == 2 and result["unassignable_count"] == 0
    pairs = [
        (row["proposal_code"], row["reviewer_code"])
        for row in result["assigned"]  # type: ignore[union-attr]
    ]
    assert pairs == [
        ("prop-1", "chair-1"),
        ("prop-1", "rev-1"),
        ("prop-2", "rev-2"),
        ("prop-2", "rev-3"),
    ]
    loads = {row["reviewer_code"]: row["load"] for row in result["loads"]}  # type: ignore[union-attr]
    assert loads == {"chair-1": 1, "pi-1": 0, "rev-1": 1, "rev-2": 1, "rev-3": 1}
    # Idempotent top-up: a second run assigns nothing new.
    again = auto(tac_store)
    assert again["assigned_count"] == 0 and again["unassignable_count"] == 0


def test_auto_assign_buffer_conflicts_and_unassignable(tac_store: Store) -> None:
    seed_panel(tac_store)
    declare(tac_store, "rev-1", proposal_code="prop-1", reason="competing")
    declare(tac_store, "rev-2", institution_code="astro-inst", reason="PI institution")
    declare(tac_store, "rev-3", institution_code="other-inst", reason="co-I institution")
    # Eligible: chair-1 only; target 2+1 buffer cannot be met.
    result = auto(tac_store, buffer=1)
    assert result["assigned_count"] == 1
    assert result["unassignable_count"] == 1
    short = result["unassignable"][0]  # type: ignore[index]
    assert short["proposal_code"] == "prop-1" and short["shortfall"] == 2
    assert short["excluded"]["principal-investigator"] >= 1
    assert short["excluded"]["declared-proposal-conflict"] >= 1
    assert short["excluded"]["declared-institution-conflict"] >= 1
