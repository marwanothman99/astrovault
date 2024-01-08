import pytest

from astrovault.cycles import create_cycle, get_cycle, list_cycles, set_cycle_status
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.people import create_institution, create_investigator, set_investigator_status
from astrovault.proposals import (
    add_co_investigator,
    create_proposal,
    decide_proposal,
    get_proposal,
    list_co_investigators,
    list_proposals,
    submit_proposal,
    withdraw_proposal,
)
from astrovault.registry_common import Page
from astrovault.reviews import add_review
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code


def file_review(
    store: Store, reviewer: str, score: float = 8.0, recommendation: str = "accept"
) -> dict:
    return add_review(
        store,
        actor=ACTOR,
        proposal_code="prop-1",
        reviewer_code=reviewer,
        score=score,
        recommendation=recommendation,
    )


def seed_people(store: Store) -> None:
    create_institution(store, actor=ACTOR, code="astro-inst", name="Astronomy Institute")
    for code, role in (
        ("pi-1", "principal-investigator"),
        ("co-1", "co-investigator"),
        ("rev-1", "observer"),
        ("rev-2", "observer"),
    ):
        create_investigator(
            store,
            actor=ACTOR,
            code=code,
            institution_code="astro-inst",
            full_name=f"Person {code}",
            email=f"{code}@example.org",
            role=role,
        )


def seed_cycle(store: Store, *, min_reviews: int = 2, cap: str = "100") -> None:
    create_cycle(
        store,
        actor=ACTOR,
        code="cycle-2027a",
        name="2027A",
        starts_on="2027-02-01",
        ends_on="2027-07-31",
        min_reviews=min_reviews,
        max_requested_hours=cap,
    )


def seed_proposal(
    store: Store, *, code: str = "prop-1", hours: str = "40", abstract: str = "We observe."
) -> None:
    create_proposal(
        store,
        actor=ACTOR,
        code=code,
        cycle_code="cycle-2027a",
        pi_code="pi-1",
        title="Exoplanet transits",
        abstract=abstract,
        science_category="exoplanets",
        requested_hours=hours,
    )


def open_cycle(store: Store) -> None:
    set_cycle_status(store, actor=ACTOR, code="cycle-2027a", status="open")


def test_cycle_validation_and_lifecycle(store: Store) -> None:
    with raises_code(ValidationError, "invalid_date_range"):
        create_cycle(
            store,
            actor=ACTOR,
            code="cycle-bad",
            name="Bad",
            starts_on="2027-07-31",
            ends_on="2027-02-01",
            max_requested_hours="10",
        )
    with pytest.raises(ValidationError):
        create_cycle(
            store,
            actor=ACTOR,
            code="cycle-bad",
            name="Bad",
            starts_on="2027-02-01",
            ends_on="2027-07-31",
            min_reviews=0,
            max_requested_hours="10",
        )
    seed_cycle(store)
    assert get_cycle(store, "cycle-2027a")["status"] == "draft"
    with pytest.raises(StateError):  # draft cannot jump straight to review
        set_cycle_status(store, actor=ACTOR, code="cycle-2027a", status="review")
    open_cycle(store)
    set_cycle_status(store, actor=ACTOR, code="cycle-2027a", status="review")
    set_cycle_status(store, actor=ACTOR, code="cycle-2027a", status="closed")
    with pytest.raises(StateError):
        set_cycle_status(store, actor=ACTOR, code="cycle-2027a", status="open")
    rows, total = list_cycles(store, Page(status="closed", search="2027"))
    assert total == 1 and rows[0]["code"] == "cycle-2027a"
    with raises_code(NotFoundError, "cycle_not_found"):
        get_cycle(store, "nowhere")


def test_proposal_creation_rules(store: Store) -> None:
    seed_people(store)
    seed_cycle(store, cap="50")
    with raises_code(ValidationError, "exceeds_cycle_cap"):
        seed_proposal(store, hours="60")
    with pytest.raises(ValidationError):  # non-positive hours
        seed_proposal(store, hours="0")
    with raises_code(ConflictError, "pi_role_required"):
        create_proposal(
            store,
            actor=ACTOR,
            code="prop-x",
            cycle_code="cycle-2027a",
            pi_code="co-1",
            title="X",
            science_category="stellar",
            requested_hours="5",
        )
    set_investigator_status(store, actor=ACTOR, code="pi-1", status="suspended")
    with raises_code(ConflictError, "pi_not_active"):
        seed_proposal(store)
    set_investigator_status(store, actor=ACTOR, code="pi-1", status="active")
    seed_proposal(store)
    assert get_proposal(store, "prop-1")["status"] == "draft"
    rows, total = list_proposals(store, cycle_code="cycle-2027a", page=Page(search="Exoplanet"))
    assert total == 1 and rows[0]["code"] == "prop-1"
    rows, total = list_proposals(store, pi_code="pi-1")
    assert total == 1
    with pytest.raises(ValidationError):
        list_proposals(store, cycle_code="cycle-2027a", pi_code="pi-1")


def test_proposal_creation_refused_in_closed_cycle(store: Store) -> None:
    seed_people(store)
    seed_cycle(store)
    set_cycle_status(store, actor=ACTOR, code="cycle-2027a", status="closed")
    with raises_code(StateError, "cycle_closed"):
        seed_proposal(store)


def test_co_investigator_rules(store: Store) -> None:
    seed_people(store)
    seed_cycle(store)
    seed_proposal(store)
    added = add_co_investigator(
        store, actor=ACTOR, proposal_code="prop-1", investigator_code="co-1"
    )
    assert added["investigator_code"] == "co-1"
    with raises_code(ConflictError, "co_investigator_exists"):
        add_co_investigator(store, actor=ACTOR, proposal_code="prop-1", investigator_code="co-1")
    with raises_code(ConflictError, "co_investigator_is_pi"):
        add_co_investigator(store, actor=ACTOR, proposal_code="prop-1", investigator_code="pi-1")
    rows, total = list_co_investigators(store, "prop-1")
    assert total == 1 and rows[0]["full_name"] == "Person co-1"
    set_investigator_status(store, actor=ACTOR, code="rev-1", status="suspended")
    with raises_code(ConflictError, "investigator_not_active"):
        add_co_investigator(store, actor=ACTOR, proposal_code="prop-1", investigator_code="rev-1")
    set_investigator_status(store, actor=ACTOR, code="rev-1", status="active")
    open_cycle(store)
    submit_proposal(store, actor=ACTOR, code="prop-1")
    with raises_code(StateError, "proposal_not_draft"):
        add_co_investigator(store, actor=ACTOR, proposal_code="prop-1", investigator_code="rev-1")


def test_submit_and_withdraw_rules(store: Store) -> None:
    seed_people(store)
    seed_cycle(store)
    seed_proposal(store, abstract="")
    with raises_code(StateError, "cycle_not_open"):
        submit_proposal(store, actor=ACTOR, code="prop-1")
    open_cycle(store)
    with raises_code(ValidationError, "abstract_required"):
        submit_proposal(store, actor=ACTOR, code="prop-1")
    seed_proposal(store, code="prop-2")
    submitted = submit_proposal(store, actor=ACTOR, code="prop-2")
    assert submitted["status"] == "submitted" and submitted["submitted_at"]
    with pytest.raises(StateError):  # cannot submit twice
        submit_proposal(store, actor=ACTOR, code="prop-2")
    withdrawn = withdraw_proposal(store, actor=ACTOR, code="prop-2")
    assert withdrawn["status"] == "withdrawn"
    with pytest.raises(StateError):  # withdrawn is terminal
        withdraw_proposal(store, actor=ACTOR, code="prop-2")


def test_decide_requires_review_quorum(store: Store) -> None:
    seed_people(store)
    seed_cycle(store, min_reviews=2)
    seed_proposal(store)
    open_cycle(store)
    submit_proposal(store, actor=ACTOR, code="prop-1")
    with raises_code(StateError, "cycle_not_in_review"):
        decide_proposal(store, actor=ACTOR, code="prop-1", decision="accepted")
    set_cycle_status(store, actor=ACTOR, code="cycle-2027a", status="review")
    file_review(store, "rev-1", score=8.0, recommendation="accept")
    with raises_code(ConflictError, "insufficient_reviews"):
        decide_proposal(store, actor=ACTOR, code="prop-1", decision="accepted")
    file_review(store, "rev-2", score=7.5, recommendation="accept-with-conditions")
    decided = decide_proposal(store, actor=ACTOR, code="prop-1", decision="accepted")
    assert decided["status"] == "accepted" and decided["decided_at"]
    with pytest.raises(StateError):  # accepted is terminal
        withdraw_proposal(store, actor=ACTOR, code="prop-1")
    with pytest.raises(ValidationError):
        decide_proposal(store, actor=ACTOR, code="prop-1", decision="maybe")
