"""Panel recommendations: rank uniqueness, quorum, decision consumption."""

from astrovault.cycles import set_cycle_status
from astrovault.errors import ConflictError, StateError
from astrovault.panel_recommendations import (
    create_recommendation,
    finalise_recommendation,
    list_recommendations,
    quorum_required,
    update_recommendation,
)
from astrovault.proposals import decide_proposal
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code
from tests.test_proposals import file_review
from tests.test_tac_panels import seed_panel


def recommend(store: Store, minutes: int = 1800, rank: int = 1, proposal: str = "prop-1") -> dict:
    return create_recommendation(
        store,
        actor=ACTOR,
        code="panel-exo",
        proposal_code=proposal,
        recommended_minutes=minutes,
        rank=rank,
        rationale="Strong science, feasible cadence.",
    )


def review(store: Store, reviewer: str) -> None:
    file_review(store, reviewer)


def test_quorum_arithmetic() -> None:
    assert [quorum_required(n) for n in (1, 2, 3, 4, 5, 6)] == [1, 1, 2, 2, 3, 3]


def test_recommendation_validation_and_rank_uniqueness(tac_store: Store) -> None:
    seed_panel(tac_store)
    with raises_code(ConflictError, "recommendation_exceeds_requested"):
        recommend(tac_store, minutes=40 * 60 + 1)
    row = recommend(tac_store)
    assert row["status"] == "draft"
    with raises_code(ConflictError, "recommendation_conflict"):
        recommend(tac_store, rank=2)  # same proposal twice
    rows, total = list_recommendations(tac_store, panel_code="panel-exo")
    assert total == 1 and rows[0]["rank"] == 1
    updated = update_recommendation(
        tac_store, actor=ACTOR, recommendation_id=int(row["id"]), recommended_minutes=1200, rank=3
    )
    assert updated["recommended_minutes"] == 1200 and updated["rank"] == 3


def test_finalise_needs_quorum_of_reviewing_members(tac_store: Store) -> None:
    seed_panel(tac_store)  # five members, quorum three
    row = recommend(tac_store)
    with raises_code(ConflictError, "recommendation_quorum_not_met"):
        finalise_recommendation(tac_store, actor=ACTOR, recommendation_id=int(row["id"]))
    set_cycle_status(tac_store, actor=ACTOR, code="cycle-2027a", status="review")
    review(tac_store, "rev-1")
    review(tac_store, "rev-2")
    with raises_code(ConflictError, "recommendation_quorum_not_met"):
        finalise_recommendation(tac_store, actor=ACTOR, recommendation_id=int(row["id"]))
    review(tac_store, "chair-1")
    final = finalise_recommendation(tac_store, actor=ACTOR, recommendation_id=int(row["id"]))
    assert final["status"] == "final" and final["finalised_by"] == ACTOR
    with raises_code(StateError, "already_in_state"):
        finalise_recommendation(tac_store, actor=ACTOR, recommendation_id=int(row["id"]))
    with raises_code(StateError, "recommendation_final"):
        update_recommendation(tac_store, actor=ACTOR, recommendation_id=int(row["id"]), rank=9)


def test_decide_consumes_final_recommendation(tac_store: Store) -> None:
    seed_panel(tac_store)
    row = recommend(tac_store, minutes=1500, rank=1)
    set_cycle_status(tac_store, actor=ACTOR, code="cycle-2027a", status="review")
    for reviewer in ("rev-1", "rev-2", "chair-1"):
        review(tac_store, reviewer)
    with raises_code(StateError, "recommendation_not_final"):
        decide_proposal(
            tac_store, actor=ACTOR, code="prop-1", decision="accepted", panel_code="panel-exo"
        )
    finalise_recommendation(tac_store, actor=ACTOR, recommendation_id=int(row["id"]))
    decided = decide_proposal(
        tac_store, actor=ACTOR, code="prop-1", decision="accepted", panel_code="panel-exo"
    )
    assert decided["status"] == "accepted"
    assert decided["recommended_minutes"] == 1500
    assert decided["allocation_suggestion_minutes"] == 1500
    assert decided["recommendation_rank"] == 1


def test_decide_without_panel_unchanged(tac_store: Store) -> None:
    set_cycle_status(tac_store, actor=ACTOR, code="cycle-2027a", status="review")
    review(tac_store, "rev-1")
    review(tac_store, "rev-2")
    decided = decide_proposal(tac_store, actor=ACTOR, code="prop-1", decision="rejected")
    assert decided["status"] == "rejected" and "recommended_minutes" not in decided
