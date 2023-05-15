import pytest

from astrovault.allocations import (
    award_allocation,
    decline_allocation,
    expire_allocation,
    list_allocations,
)
from astrovault.cycles import set_cycle_status
from astrovault.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    StateError,
    ValidationError,
)
from astrovault.people import set_investigator_status
from astrovault.proposals import (
    add_co_investigator,
    decide_proposal,
    get_proposal,
    submit_proposal,
)
from astrovault.reviews import add_review, list_reviews
from astrovault.store import Store
from astrovault.telescopes import set_telescope_status
from tests.conftest import ACTOR
from tests.test_proposals import open_cycle, seed_cycle, seed_people, seed_proposal
from tests.test_registry import seed_telescope


def submitted_in_review(store: Store) -> None:
    seed_people(store)
    seed_cycle(store, min_reviews=1)
    seed_proposal(store)
    add_co_investigator(store, actor=ACTOR, proposal_code="prop-1", investigator_code="co-1")
    open_cycle(store)
    submit_proposal(store, actor=ACTOR, code="prop-1")
    set_cycle_status(store, actor=ACTOR, code="cycle-2027a", status="review")


def accepted_proposal(store: Store) -> None:
    seed_telescope(store)
    submitted_in_review(store)
    add_review(
        store,
        actor=ACTOR,
        proposal_code="prop-1",
        reviewer_code="rev-1",
        score=9.0,
        recommendation="accept",
    )
    decide_proposal(store, actor=ACTOR, code="prop-1", decision="accepted")


def test_review_segregation_of_duties(store: Store) -> None:
    submitted_in_review(store)
    for conflicted in ("pi-1", "co-1"):
        with pytest.raises(PermissionDeniedError) as caught:
            add_review(
                store,
                actor=ACTOR,
                proposal_code="prop-1",
                reviewer_code=conflicted,
                score=10.0,
                recommendation="accept",
            )
        assert caught.value.code == "reviewer_conflict_of_interest"
        assert caught.value.exit_code == 1


def test_review_rules_and_first_review_transition(store: Store) -> None:
    seed_people(store)
    seed_cycle(store, min_reviews=1)
    seed_proposal(store)
    with pytest.raises(StateError) as caught:  # still a draft
        add_review(
            store,
            actor=ACTOR,
            proposal_code="prop-1",
            reviewer_code="rev-1",
            score=5.0,
            recommendation="revise",
        )
    assert caught.value.code == "proposal_not_submitted"
    open_cycle(store)
    submit_proposal(store, actor=ACTOR, code="prop-1")
    with pytest.raises(StateError) as caught:  # cycle open, not yet in review
        add_review(
            store,
            actor=ACTOR,
            proposal_code="prop-1",
            reviewer_code="rev-1",
            score=5.0,
            recommendation="revise",
        )
    assert caught.value.code == "cycle_not_in_review"
    set_cycle_status(store, actor=ACTOR, code="cycle-2027a", status="review")
    with pytest.raises(ValidationError):  # score out of range
        add_review(
            store,
            actor=ACTOR,
            proposal_code="prop-1",
            reviewer_code="rev-1",
            score=10.5,
            recommendation="accept",
        )
    set_investigator_status(store, actor=ACTOR, code="rev-2", status="suspended")
    with pytest.raises(ConflictError) as caught:
        add_review(
            store,
            actor=ACTOR,
            proposal_code="prop-1",
            reviewer_code="rev-2",
            score=5.0,
            recommendation="revise",
        )
    assert caught.value.code == "reviewer_not_active"
    review = add_review(
        store,
        actor=ACTOR,
        proposal_code="prop-1",
        reviewer_code="rev-1",
        score=8.0,
        recommendation="accept",
        comment="Strong case.",
    )
    assert review["score"] == 8.0
    assert get_proposal(store, "prop-1")["status"] == "under_review"
    with pytest.raises(ConflictError) as caught:  # one review per reviewer
        add_review(
            store,
            actor=ACTOR,
            proposal_code="prop-1",
            reviewer_code="rev-1",
            score=1.0,
            recommendation="reject",
        )
    assert caught.value.code == "review_exists"
    rows, total = list_reviews(store, "prop-1")
    assert total == 1 and rows[0]["comment"] == "Strong case."
    with pytest.raises(NotFoundError):
        list_reviews(store, "nowhere")


def test_allocation_cap_arithmetic(store: Store) -> None:
    accepted_proposal(store)  # requested 40h on tel-1's network
    first = award_allocation(
        store, actor=ACTOR, proposal_code="prop-1", telescope_code="tel-1", allocated_hours=25.0
    )
    assert first["status"] == "awarded"
    with pytest.raises(ConflictError) as caught:  # 25 + 20 > 40 requested
        award_allocation(
            store, actor=ACTOR, proposal_code="prop-1", telescope_code="tel-1", allocated_hours=20.0
        )
    assert caught.value.code == "allocation_exceeds_requested"
    second = award_allocation(
        store, actor=ACTOR, proposal_code="prop-1", telescope_code="tel-1", allocated_hours=15.0
    )
    assert second["allocated_hours"] == 15.0  # exactly at the cap is allowed
    declined = decline_allocation(store, actor=ACTOR, allocation_id=int(second["id"]))
    assert declined["status"] == "declined"
    with pytest.raises(StateError):  # declined is terminal
        decline_allocation(store, actor=ACTOR, allocation_id=int(second["id"]))
    # Declining freed 15h, so a fresh 15h award fits again.
    third = award_allocation(
        store, actor=ACTOR, proposal_code="prop-1", telescope_code="tel-1", allocated_hours=15.0
    )
    expired = expire_allocation(store, actor=ACTOR, allocation_id=int(third["id"]))
    assert expired["status"] == "expired"
    rows, total = list_allocations(store, proposal_code="prop-1", status="awarded")
    assert total == 1 and rows[0]["id"] == first["id"]
    rows, total = list_allocations(store, telescope_code="tel-1")
    assert total == 3
    with pytest.raises(NotFoundError) as caught:
        decline_allocation(store, actor=ACTOR, allocation_id=9999)
    assert caught.value.code == "allocation_not_found"


def test_allocation_requires_accepted_and_live_telescope(store: Store) -> None:
    seed_telescope(store)
    submitted_in_review(store)
    with pytest.raises(StateError) as caught:  # not yet accepted
        award_allocation(
            store, actor=ACTOR, proposal_code="prop-1", telescope_code="tel-1", allocated_hours=5.0
        )
    assert caught.value.code == "proposal_not_accepted"
    add_review(
        store,
        actor=ACTOR,
        proposal_code="prop-1",
        reviewer_code="rev-1",
        score=9.0,
        recommendation="accept",
    )
    decide_proposal(store, actor=ACTOR, code="prop-1", decision="accepted")
    set_telescope_status(store, actor=ACTOR, code="tel-1", status="decommissioned")
    with pytest.raises(ConflictError) as caught:
        award_allocation(
            store, actor=ACTOR, proposal_code="prop-1", telescope_code="tel-1", allocated_hours=5.0
        )
    assert caught.value.code == "telescope_decommissioned"
    with pytest.raises(ValidationError):  # non-positive award
        award_allocation(
            store, actor=ACTOR, proposal_code="prop-1", telescope_code="tel-1", allocated_hours=0.0
        )
