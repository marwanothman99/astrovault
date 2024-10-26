"""Review assignments: eligibility, completion link, decline, overdue."""

from astrovault.cycles import set_cycle_status
from astrovault.errors import ConflictError, PermissionDeniedError, StateError, ValidationError
from astrovault.review_assignments import (
    assign_review,
    complete_assignment,
    decline_assignment,
    get_assignment,
    list_assignments,
)
from astrovault.reviews import add_review
from astrovault.store import Store
from astrovault.tac_panels import declare_conflict, remove_panel_member
from tests.conftest import ACTOR, raises_code
from tests.test_tac_panels import seed_panel, seed_tac


def assign(store: Store, reviewer: str = "rev-1", due: str = "2027-03-01") -> dict:
    return assign_review(
        store,
        actor=ACTOR,
        panel_code="panel-exo",
        proposal_code="prop-1",
        reviewer_code=reviewer,
        due_on=due,
    )


def test_manual_assignment_and_duplicates(store: Store) -> None:
    seed_tac(store)
    seed_panel(store)
    row = assign(store)
    assert row["status"] == "assigned" and row["derived_status"] == "assigned"
    assert row["overdue"] is False or row["due_on"] == "2027-03-01"
    with raises_code(ConflictError, "assignment_exists"):
        assign(store)
    with raises_code(ConflictError, "panel_member_missing"):
        assign(store, "co-1")
    rows, total = list_assignments(store, panel_code="panel-exo")
    assert total == 1 and rows[0]["id"] == row["id"]
    assert get_assignment(store, int(row["id"]), as_of="2027-03-02")["derived_status"] == "overdue"
    rows, total = list_assignments(store, status="overdue", as_of="2027-03-02")
    assert total == 1
    rows, total = list_assignments(store, status="overdue", as_of="2027-03-01")
    assert total == 0  # due that day is not yet overdue


def test_assignment_respects_segregation_and_conflicts(store: Store) -> None:
    seed_tac(store)
    seed_panel(store)
    with raises_code(PermissionDeniedError, "reviewer_conflict_of_interest"):
        assign(store, "pi-1")
    declare_conflict(
        store,
        actor=ACTOR,
        panel_code="panel-exo",
        investigator_code="rev-1",
        institution_code="astro-inst",
        reason="same institution as PI",
    )
    with raises_code(PermissionDeniedError, "reviewer_conflict_of_interest"):
        assign(store, "rev-1")
    declare_conflict(
        store,
        actor=ACTOR,
        panel_code="panel-exo",
        investigator_code="rev-2",
        proposal_code="prop-1",
        reason="competing",
    )
    with raises_code(PermissionDeniedError, "reviewer_conflict_of_interest"):
        assign(store, "rev-2")
    assert assign(store, "rev-3")["reviewer_code"] == "rev-3"


def test_assignment_scope_and_panel_state(store: Store) -> None:
    seed_tac(store)
    seed_panel(store, activate=False)
    with raises_code(StateError, "panel_not_active"):
        assign(store)


def test_complete_requires_review_and_links_it(store: Store) -> None:
    seed_tac(store)
    seed_panel(store)
    row = assign(store)
    with raises_code(ConflictError, "assignment_review_required"):
        complete_assignment(store, actor=ACTOR, assignment_id=int(row["id"]))
    set_cycle_status(store, actor=ACTOR, code="cycle-2027a", status="review")
    review = add_review(
        store,
        actor=ACTOR,
        proposal_code="prop-1",
        reviewer_code="rev-1",
        score=8.0,
        recommendation="accept",
    )
    done = complete_assignment(store, actor=ACTOR, assignment_id=int(row["id"]))
    assert done["status"] == "completed" and done["review_id"] == review["id"]
    with raises_code(StateError, "already_in_state"):
        complete_assignment(store, actor=ACTOR, assignment_id=int(row["id"]))
    with raises_code(ConflictError, "review_exists"):
        assign(store)  # already reviewed: no fresh assignment


def test_decline_requires_reason_and_frees_reassignment(store: Store) -> None:
    seed_tac(store)
    seed_panel(store)
    row = assign(store)
    with raises_code(ValidationError, "blank_field"):
        decline_assignment(store, actor=ACTOR, assignment_id=int(row["id"]), reason=" ")
    with raises_code(ConflictError, "panel_member_has_assignments"):
        remove_panel_member(store, actor=ACTOR, panel_code="panel-exo", investigator_code="rev-1")
    declined = decline_assignment(
        store, actor=ACTOR, assignment_id=int(row["id"]), reason="too busy"
    )
    assert declined["status"] == "declined" and declined["decline_reason"] == "too busy"
    again = assign(store)
    assert again["id"] != row["id"] and again["status"] == "assigned"
    rows, total = list_assignments(store, proposal_code="prop-1", status="declined")
    assert total == 1
