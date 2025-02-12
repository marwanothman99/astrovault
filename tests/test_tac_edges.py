"""Edge branches: inactive people, closed cycles, scope, stale rights."""

from astrovault.archive import withdraw_product
from astrovault.cycles import set_cycle_status
from astrovault.data_rights import (
    approve_extension,
    computed_embargo,
    get_extension,
    reject_extension,
)
from astrovault.errors import ConflictError, StateError, ValidationError
from astrovault.panel_recommendations import (
    final_recommendation,
    get_recommendation,
    update_recommendation,
)
from astrovault.people import set_investigator_status
from astrovault.proposals import submit_proposal, withdraw_proposal
from astrovault.research_programs import link_proposal
from astrovault.review_assignments import _insert_assignment, complete_assignment
from astrovault.store import Store
from astrovault.tac_panels import proposal_in_panel_scope, remove_panel_member, set_panel_status
from tests.conftest import ACTOR, make_institution, make_investigator, make_proposal, raises_code
from tests.test_data_rights import extension
from tests.test_panel_recommendations import recommend
from tests.test_products import product
from tests.test_proposals import file_review
from tests.test_research_programs import make_program, seed_second_cycle
from tests.test_review_assignments import _extra_proposal, assign, auto
from tests.test_tac_panels import blockers, declare, make_panel, seed_panel


def test_panel_inactive_chair_and_closed_cycle(tac_store: Store) -> None:
    set_investigator_status(tac_store, actor=ACTOR, code="chair-1", status="suspended")
    with raises_code(ConflictError, "chair_not_active"):
        make_panel(tac_store, "panel-x", name="X")
    set_investigator_status(tac_store, actor=ACTOR, code="chair-1", status="active")
    seed_panel(tac_store, activate=False)
    set_cycle_status(tac_store, actor=ACTOR, code="cycle-2027a", status="review")
    set_cycle_status(tac_store, actor=ACTOR, code="cycle-2027a", status="closed")
    with raises_code(StateError, "cycle_closed"):
        set_panel_status(tac_store, actor=ACTOR, code="panel-exo", status="active")
    with raises_code(StateError, "cycle_closed"):
        make_panel(tac_store, "panel-y", name="Y")
    panel = tac_store.fetch("tac_panels", "panel-exo", "panel")
    proposal = tac_store.fetch("proposals", "prop-1", "proposal")
    assert proposal_in_panel_scope(panel, proposal) is True
    assert proposal_in_panel_scope({**panel, "cycle_code": "other"}, proposal) is False


def test_assignment_scope_state_and_inactive(tac_store: Store) -> None:
    seed_panel(tac_store)
    _extra_proposal(tac_store, "prop-stellar", category="stellar")
    with raises_code(ConflictError, "proposal_outside_panel_scope"):
        assign(tac_store, "rev-1", proposal="prop-stellar")
    make_proposal(tac_store, "prop-draft", title="Draft", abstract="x", requested_hours="5")
    with raises_code(StateError, "proposal_not_submitted"):
        assign(tac_store, "rev-1", proposal="prop-draft")
    set_investigator_status(tac_store, actor=ACTOR, code="rev-1", status="suspended")
    with raises_code(ConflictError, "reviewer_not_active"):
        assign(tac_store, "rev-1")
    # The partial unique index backstops a racing duplicate insert.
    assign(tac_store, "rev-2")
    with tac_store.transaction(), raises_code(ConflictError, "assignment_exists"):
        _insert_assignment(tac_store, ACTOR, "panel-exo", "prop-1", "rev-2", "2027-03-01")


def test_auto_assign_covering_and_inactive_exclusions(tac_store: Store) -> None:
    seed_panel(tac_store)
    assign(tac_store, "rev-1")
    set_investigator_status(tac_store, actor=ACTOR, code="rev-2", status="suspended")
    result = auto(tac_store, buffer=3)
    assert result["unassignable_count"] == 1
    excluded = result["unassignable"][0]["excluded"]  # type: ignore[index]
    assert excluded["already-covering"] >= 1 and excluded["not-active"] >= 1


def test_recommendation_edges(tac_store: Store) -> None:
    seed_panel(tac_store)
    _extra_proposal(tac_store, "prop-2")
    _extra_proposal(tac_store, "prop-stellar", category="stellar")
    with raises_code(ConflictError, "proposal_outside_panel_scope"):
        recommend(tac_store, minutes=60, proposal="prop-stellar")
    first = recommend(tac_store, minutes=60)
    second = recommend(tac_store, minutes=60, rank=2, proposal="prop-2")
    with raises_code(ConflictError, "recommendation_conflict"):
        update_recommendation(tac_store, actor=ACTOR, recommendation_id=int(second["id"]), rank=1)
    updated = update_recommendation(
        tac_store, actor=ACTOR, recommendation_id=int(second["id"]), rationale="revised"
    )
    assert updated["rationale"] == "revised"
    assert get_recommendation(tac_store, int(first["id"]))["rank"] == 1
    with raises_code(ConflictError, "recommendation_missing"):
        final_recommendation(tac_store, panel_code="panel-exo", proposal_code="prop-stellar")


def test_research_program_edges(tac_store: Store) -> None:
    set_investigator_status(tac_store, actor=ACTOR, code="pi-1", status="suspended")
    with raises_code(ConflictError, "pi_not_active"):
        make_program(tac_store, "ltp-x", title="X", cycles_span=2, total_requested_hours="10")
    set_investigator_status(tac_store, actor=ACTOR, code="pi-1", status="active")
    make_program(tac_store, "ltp-x", title="X", cycles_span=2, total_requested_hours="10")
    seed_second_cycle(tac_store)
    # A proposal led by another PI cannot link to pi-1's program.
    make_investigator(tac_store, "pi-2", role="principal-investigator")
    make_proposal(
        tac_store,
        "prop-other",
        cycle_code="cycle-2027b",
        pi_code="pi-2",
        title="Other",
        abstract="x",
        science_category="stellar",
        requested_hours="5",
    )
    with raises_code(ConflictError, "program_pi_mismatch"):
        link_proposal(tac_store, actor=ACTOR, proposal_code="prop-other", program_code="ltp-x")
    submit_proposal(tac_store, actor=ACTOR, code="prop-other")
    withdraw_proposal(tac_store, actor=ACTOR, code="prop-other")
    with raises_code(StateError, "proposal_not_live"):
        link_proposal(tac_store, actor=ACTOR, proposal_code="prop-other", program_code=None)


def test_data_rights_edges(store: Store, run_with_target: Store) -> None:
    assert computed_embargo(store, run_code=None, exposure=None) is None
    assert computed_embargo(store, run_code="ghost-run", exposure=None) is None
    product(store, proprietary_until="2027-12-31")
    row = extension(store, months=3, actor="requester", reason="x")
    assert get_extension(store, int(row["id"]))["status"] == "pending"
    with raises_code(ValidationError, "blank_field"):
        reject_extension(store, actor="decider", extension_id=int(row["id"]), reason=" ")
    withdraw_product(store, actor=ACTOR, code="raw-1", reason="corrupt")
    with raises_code(StateError, "product_withdrawn"):
        approve_extension(store, actor="decider", extension_id=int(row["id"]))
    with raises_code(StateError, "product_withdrawn"):
        extension(store, months=1, actor="requester", reason="x")


def test_blockers_co_investigator_and_unrelated_conflict(tac_store: Store) -> None:
    seed_panel(tac_store)
    assert blockers(tac_store, "co-1") == ["co-investigator"]
    make_institution(tac_store, "third-inst", name="Third Institute")
    declare(tac_store, "rev-1", institution_code="third-inst", reason="unrelated to this proposal")
    assert blockers(tac_store, "rev-1") == []


def test_auto_assign_ignores_former_member_load(tac_store: Store) -> None:
    seed_panel(tac_store)
    row = assign(tac_store, "rev-3")
    set_cycle_status(tac_store, actor=ACTOR, code="cycle-2027a", status="review")
    file_review(tac_store, "rev-3", score=7.0)
    complete_assignment(tac_store, actor=ACTOR, assignment_id=int(row["id"]))
    remove_panel_member(tac_store, actor=ACTOR, code="panel-exo", investigator_code="rev-3")
    result = auto(tac_store)
    assert result["assigned_count"] == 1  # rev-3's review still covers one slot
    assert all(load["reviewer_code"] != "rev-3" for load in result["loads"])  # type: ignore[union-attr]
