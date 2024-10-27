"""Long-term programs: creation, proposal links, progress accounting."""

from astrovault.allocations import award_allocation
from astrovault.cycles import create_cycle, set_cycle_status
from astrovault.errors import ConflictError, StateError, ValidationError
from astrovault.proposals import create_proposal, decide_proposal, submit_proposal
from astrovault.research_programs import (
    create_research_program,
    get_research_program,
    link_proposal,
    list_research_programs,
    program_progress,
    set_research_program_status,
)
from astrovault.reviews import add_review
from astrovault.run_lifecycle import complete_run, start_run
from astrovault.runs import create_run
from astrovault.store import Store
from tests.conftest import ACTOR, make_site, make_telescope, raises_code
from tests.test_tac_panels import seed_tac


def seed_program(store: Store) -> None:
    create_research_program(
        store,
        actor=ACTOR,
        code="ltp-transits",
        pi_code="pi-1",
        title="Five-cycle transit survey",
        cycles_span=5,
        total_requested_hours="200",
    )


def test_program_creation_rules(store: Store) -> None:
    seed_tac(store)
    seed_program(store)
    program = get_research_program(store, "ltp-transits")
    assert program["total_requested_minutes"] == 200 * 60 and program["status"] == "active"
    with raises_code(ConflictError, "pi_role_required"):
        create_research_program(
            store,
            actor=ACTOR,
            code="ltp-bad",
            pi_code="rev-1",
            title="Bad",
            cycles_span=2,
            total_requested_hours="10",
        )
    with raises_code(ValidationError, "out_of_range"):
        create_research_program(
            store,
            actor=ACTOR,
            code="ltp-bad",
            pi_code="pi-1",
            title="Bad",
            cycles_span=0,
            total_requested_hours="10",
        )
    _rows, total = list_research_programs(store, pi_code="pi-1")
    assert total == 1


def test_proposal_link_at_creation_and_later(store: Store) -> None:
    seed_tac(store)
    seed_program(store)
    linked = link_proposal(store, actor=ACTOR, proposal_code="prop-1", program_code="ltp-transits")
    assert linked["program_code"] == "ltp-transits"
    created = create_proposal(
        store,
        actor=ACTOR,
        code="prop-2",
        cycle_code="cycle-2027a",
        pi_code="pi-1",
        title="More transits",
        abstract="We observe.",
        science_category="exoplanets",
        requested_hours="10",
        program_code="ltp-transits",
    )
    assert created["program_code"] == "ltp-transits"
    unlinked = link_proposal(store, actor=ACTOR, proposal_code="prop-2", program_code=None)
    assert unlinked["program_code"] is None


def test_terminated_program_blocks_new_links(store: Store) -> None:
    seed_tac(store)
    seed_program(store)
    set_research_program_status(store, actor=ACTOR, code="ltp-transits", status="terminated")
    with raises_code(StateError, "program_not_active"):
        link_proposal(store, actor=ACTOR, proposal_code="prop-1", program_code="ltp-transits")
    with raises_code(StateError, "program_not_active"):
        create_proposal(
            store,
            actor=ACTOR,
            code="prop-2",
            cycle_code="cycle-2027a",
            pi_code="pi-1",
            title="Late",
            abstract="We observe.",
            science_category="exoplanets",
            requested_hours="10",
            program_code="ltp-transits",
        )
    with raises_code(StateError, "invalid_transition"):
        set_research_program_status(store, actor=ACTOR, code="ltp-transits", status="completed")


def test_program_progress_across_cycles(store: Store) -> None:
    seed_tac(store)
    seed_program(store)
    link_proposal(store, actor=ACTOR, proposal_code="prop-1", program_code="ltp-transits")
    # Second cycle with a second linked proposal.
    create_cycle(
        store,
        actor=ACTOR,
        code="cycle-2027b",
        name="2027B",
        starts_on="2027-08-01",
        ends_on="2028-01-31",
        min_reviews=1,
        max_requested_hours="100",
    )
    set_cycle_status(store, actor=ACTOR, code="cycle-2027b", status="open")
    create_proposal(
        store,
        actor=ACTOR,
        code="prop-2",
        cycle_code="cycle-2027b",
        pi_code="pi-1",
        title="Transits II",
        abstract="We observe.",
        science_category="exoplanets",
        requested_hours="20",
        program_code="ltp-transits",
    )
    submit_proposal(store, actor=ACTOR, code="prop-2")
    # Accept prop-1, award 10h, run and complete 300 actual minutes.
    make_site(store)
    make_telescope(store)
    set_cycle_status(store, actor=ACTOR, code="cycle-2027a", status="review")
    for reviewer in ("rev-1", "rev-2"):
        add_review(
            store,
            actor=ACTOR,
            proposal_code="prop-1",
            reviewer_code=reviewer,
            score=9.0,
            recommendation="accept",
        )
    decide_proposal(store, actor=ACTOR, code="prop-1", decision="accepted")
    allocation = award_allocation(
        store,
        actor=ACTOR,
        proposal_code="prop-1",
        telescope_code="tel-1",
        allocated_hours="10",
    )
    create_run(
        store,
        actor=ACTOR,
        code="run-1",
        allocation_id=int(allocation["id"]),
        telescope_code="tel-1",
        observer_code="pi-1",
        starts_at="2027-03-01T20:00:00Z",
        ends_at="2027-03-02T02:00:00Z",
    )
    start_run(store, actor=ACTOR, code="run-1")
    complete_run(store, actor=ACTOR, code="run-1", actual_minutes=300)
    progress = program_progress(store, "ltp-transits")
    assert progress["proposals"] == 2 and progress["cycles_seen"] == 2
    assert progress["proposal_requested_minutes"] == 60 * 60
    assert progress["allocated_minutes"] == 600 and progress["used_minutes"] == 300
    assert progress["allocated_bps"] == 500  # 600 of 12000
    assert progress["completion_bps"] == 250  # 300 of 12000
    assert progress["remaining_minutes"] == 12000 - 600
    by_cycle = {row["cycle_code"]: row for row in progress["by_cycle"]}  # type: ignore[union-attr]
    assert by_cycle["cycle-2027a"]["allocated_minutes"] == 600
    assert by_cycle["cycle-2027b"]["allocated_minutes"] == 0
    assert progress["by_status"] == {"accepted": 1, "submitted": 1}
