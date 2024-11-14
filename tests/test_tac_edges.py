"""Edge branches: inactive people, closed cycles, scope, stale rights."""

from astrovault.archive import withdraw_product
from astrovault.cycles import create_cycle, set_cycle_status
from astrovault.data_rights import (
    approve_extension,
    computed_embargo,
    get_extension,
    reject_extension,
    request_extension,
)
from astrovault.errors import ConflictError, StateError, ValidationError
from astrovault.panel_recommendations import (
    create_recommendation,
    final_recommendation,
    get_recommendation,
    update_recommendation,
)
from astrovault.people import set_investigator_status
from astrovault.proposals import create_proposal, submit_proposal, withdraw_proposal
from astrovault.research_programs import create_research_program, link_proposal
from astrovault.review_assignments import _insert_assignment, assign_review, auto_assign_reviews
from astrovault.store import Store
from astrovault.tac_panels import create_panel, proposal_in_panel_scope, set_panel_status
from tests.conftest import ACTOR, raises_code
from tests.test_products import product
from tests.test_review_assignments import _extra_proposal, assign
from tests.test_tac_panels import seed_panel, seed_tac


def test_panel_inactive_chair_and_closed_cycle(store: Store) -> None:
    seed_tac(store)
    set_investigator_status(store, actor=ACTOR, code="chair-1", status="suspended")
    with raises_code(ConflictError, "chair_not_active"):
        create_panel(
            store,
            actor=ACTOR,
            code="panel-x",
            cycle_code="cycle-2027a",
            name="X",
            chair_code="chair-1",
        )
    set_investigator_status(store, actor=ACTOR, code="chair-1", status="active")
    seed_panel(store, activate=False)
    set_cycle_status(store, actor=ACTOR, code="cycle-2027a", status="review")
    set_cycle_status(store, actor=ACTOR, code="cycle-2027a", status="closed")
    with raises_code(StateError, "cycle_closed"):
        set_panel_status(store, actor=ACTOR, code="panel-exo", status="active")
    with raises_code(StateError, "cycle_closed"):
        create_panel(
            store,
            actor=ACTOR,
            code="panel-y",
            cycle_code="cycle-2027a",
            name="Y",
            chair_code="chair-1",
        )
    panel = store.fetch("tac_panels", "panel-exo", "panel")
    proposal = store.fetch("proposals", "prop-1", "proposal")
    assert proposal_in_panel_scope(panel, proposal) is True
    assert proposal_in_panel_scope({**panel, "cycle_code": "other"}, proposal) is False


def test_assignment_scope_state_and_inactive(store: Store) -> None:
    seed_tac(store)
    seed_panel(store)
    _extra_proposal(store, "prop-stellar", category="stellar")
    with raises_code(ConflictError, "proposal_outside_panel_scope"):
        assign_review(
            store,
            actor=ACTOR,
            panel_code="panel-exo",
            proposal_code="prop-stellar",
            reviewer_code="rev-1",
            due_on="2027-03-01",
        )
    create_proposal(
        store,
        actor=ACTOR,
        code="prop-draft",
        cycle_code="cycle-2027a",
        pi_code="pi-1",
        title="Draft",
        abstract="x",
        science_category="exoplanets",
        requested_hours="5",
    )
    with raises_code(StateError, "proposal_not_submitted"):
        assign_review(
            store,
            actor=ACTOR,
            panel_code="panel-exo",
            proposal_code="prop-draft",
            reviewer_code="rev-1",
            due_on="2027-03-01",
        )
    set_investigator_status(store, actor=ACTOR, code="rev-1", status="suspended")
    with raises_code(ConflictError, "reviewer_not_active"):
        assign(store, "rev-1")
    # The partial unique index backstops a racing duplicate insert.
    assign(store, "rev-2")
    with store.transaction(), raises_code(ConflictError, "assignment_exists"):
        _insert_assignment(
            store,
            actor=ACTOR,
            panel_code="panel-exo",
            proposal_code="prop-1",
            reviewer_code="rev-2",
            due_on="2027-03-01",
        )


def test_auto_assign_covering_and_inactive_exclusions(store: Store) -> None:
    seed_tac(store)
    seed_panel(store)
    assign(store, "rev-1")
    set_investigator_status(store, actor=ACTOR, code="rev-2", status="suspended")
    result = auto_assign_reviews(
        store, actor=ACTOR, panel_code="panel-exo", due_on="2027-03-01", buffer=3
    )
    assert result["unassignable_count"] == 1
    excluded = result["unassignable"][0]["excluded"]  # type: ignore[index]
    assert excluded["already-covering"] >= 1 and excluded["not-active"] >= 1


def test_recommendation_edges(store: Store) -> None:
    seed_tac(store)
    seed_panel(store)
    _extra_proposal(store, "prop-2")
    _extra_proposal(store, "prop-stellar", category="stellar")
    with raises_code(ConflictError, "proposal_outside_panel_scope"):
        create_recommendation(
            store,
            actor=ACTOR,
            panel_code="panel-exo",
            proposal_code="prop-stellar",
            recommended_minutes=60,
            rank=1,
            rationale="x",
        )
    first = create_recommendation(
        store,
        actor=ACTOR,
        panel_code="panel-exo",
        proposal_code="prop-1",
        recommended_minutes=60,
        rank=1,
        rationale="x",
    )
    second = create_recommendation(
        store,
        actor=ACTOR,
        panel_code="panel-exo",
        proposal_code="prop-2",
        recommended_minutes=60,
        rank=2,
        rationale="y",
    )
    with raises_code(ConflictError, "recommendation_conflict"):
        update_recommendation(store, actor=ACTOR, recommendation_id=int(second["id"]), rank=1)
    updated = update_recommendation(
        store, actor=ACTOR, recommendation_id=int(second["id"]), rationale="revised"
    )
    assert updated["rationale"] == "revised"
    assert get_recommendation(store, int(first["id"]))["rank"] == 1
    with raises_code(ConflictError, "recommendation_missing"):
        final_recommendation(store, panel_code="panel-exo", proposal_code="prop-stellar")


def test_research_program_edges(store: Store) -> None:
    seed_tac(store)
    set_investigator_status(store, actor=ACTOR, code="pi-1", status="suspended")
    with raises_code(ConflictError, "pi_not_active"):
        create_research_program(
            store,
            actor=ACTOR,
            code="ltp-x",
            pi_code="pi-1",
            title="X",
            cycles_span=2,
            total_requested_hours="10",
        )
    set_investigator_status(store, actor=ACTOR, code="pi-1", status="active")
    create_research_program(
        store,
        actor=ACTOR,
        code="ltp-x",
        pi_code="pi-1",
        title="X",
        cycles_span=2,
        total_requested_hours="10",
    )
    create_cycle(
        store,
        actor=ACTOR,
        code="cycle-2027b",
        name="2027B",
        starts_on="2027-08-01",
        ends_on="2028-01-31",
        max_requested_hours="100",
    )
    set_cycle_status(store, actor=ACTOR, code="cycle-2027b", status="open")
    # A proposal led by another PI cannot link (pi-1 is the program PI;
    # use a second PI created through the people factory shape).
    from tests.conftest import make_investigator

    make_investigator(store, "pi-2", role="principal-investigator")
    create_proposal(
        store,
        actor=ACTOR,
        code="prop-other",
        cycle_code="cycle-2027b",
        pi_code="pi-2",
        title="Other",
        abstract="x",
        science_category="stellar",
        requested_hours="5",
    )
    with raises_code(ConflictError, "program_pi_mismatch"):
        link_proposal(store, actor=ACTOR, proposal_code="prop-other", program_code="ltp-x")
    submit_proposal(store, actor=ACTOR, code="prop-other")
    withdraw_proposal(store, actor=ACTOR, code="prop-other")
    with raises_code(StateError, "proposal_not_live"):
        link_proposal(store, actor=ACTOR, proposal_code="prop-other", program_code=None)


def test_data_rights_edges(store: Store, run_with_target: Store) -> None:
    assert computed_embargo(store, run_code=None, exposure=None) is None
    assert computed_embargo(store, run_code="ghost-run", exposure=None) is None
    product(store, proprietary_until="2027-12-31")
    row = request_extension(
        store, actor="requester", product_code="raw-1", extension_months=3, reason="x"
    )
    assert get_extension(store, int(row["id"]))["status"] == "pending"
    with raises_code(ValidationError, "blank_field"):
        reject_extension(store, actor="decider", extension_id=int(row["id"]), reason=" ")
    withdraw_product(store, actor=ACTOR, code="raw-1", reason="corrupt")
    with raises_code(StateError, "product_withdrawn"):
        approve_extension(store, actor="decider", extension_id=int(row["id"]))
    with raises_code(StateError, "product_withdrawn"):
        request_extension(
            store, actor="requester", product_code="raw-1", extension_months=1, reason="x"
        )


def test_blockers_co_investigator_and_unrelated_conflict(store: Store) -> None:
    from astrovault.tac_panels import declare_conflict, reviewer_blockers
    from tests.conftest import make_institution

    seed_tac(store)
    seed_panel(store)
    proposal = store.fetch("proposals", "prop-1", "proposal")
    assert reviewer_blockers(
        store, panel_code="panel-exo", proposal=proposal, reviewer_code="co-1"
    ) == ["co-investigator"]
    make_institution(store, "third-inst", name="Third Institute")
    declare_conflict(
        store,
        actor=ACTOR,
        panel_code="panel-exo",
        investigator_code="rev-1",
        institution_code="third-inst",
        reason="unrelated to this proposal",
    )
    assert (
        reviewer_blockers(store, panel_code="panel-exo", proposal=proposal, reviewer_code="rev-1")
        == []
    )


def test_auto_assign_ignores_former_member_load(store: Store) -> None:
    from astrovault.cycles import set_cycle_status
    from astrovault.review_assignments import complete_assignment
    from astrovault.reviews import add_review
    from astrovault.tac_panels import remove_panel_member

    seed_tac(store)
    seed_panel(store)
    row = assign(store, "rev-3")
    set_cycle_status(store, actor=ACTOR, code="cycle-2027a", status="review")
    add_review(
        store,
        actor=ACTOR,
        proposal_code="prop-1",
        reviewer_code="rev-3",
        score=7.0,
        recommendation="accept",
    )
    complete_assignment(store, actor=ACTOR, assignment_id=int(row["id"]))
    remove_panel_member(store, actor=ACTOR, panel_code="panel-exo", investigator_code="rev-3")
    result = auto_assign_reviews(store, actor=ACTOR, panel_code="panel-exo", due_on="2027-03-01")
    assert result["assigned_count"] == 1  # rev-3's review still covers one slot
    assert all(load["reviewer_code"] != "rev-3" for load in result["loads"])  # type: ignore[union-attr]
