"""Impact reports, hand-computed (migration 19).

Scenario: prop-1 (cycle-2027a, astro-inst) awarded 2024-01-31 with
pub-1 published 2027-08-01 (42 whole months + 1 day, 25 citations)
and pub-2 accepted (5 citations); prop-2 (cycle-2027b, other-inst)
awarded 2025-02-15 with pub-3 published 2026-02-15 (12 months,
10 citations); prop-3 accepted, awarded 2022-03-10, only a draft
pub-4 (100 citations, not impact). Impact citations 40, median 10;
accepted proposals 3, any-publication 3/3, impact 2/3 = 6666 bps.
"""

from astrovault import allocations, cycles, proposals, reviews
from astrovault import publication_citations as citations
from astrovault import publication_impact as impact
from astrovault import publication_links as links
from astrovault.errors import ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, make_institution, make_investigator, raises_code
from tests.test_publications import advance, make_publication


def _accepted(store: Store, code: str, pi: str) -> None:
    proposals.create_proposal(
        store,
        actor=ACTOR,
        code=code,
        cycle_code="cycle-2027b",
        pi_code=pi,
        title=f"Proposal {code}",
        abstract="We observe.",
        science_category="exoplanets",
        requested_hours="40",
    )
    proposals.submit_proposal(store, actor=ACTOR, code=code)


def _decide_and_award(store: Store, code: str, awarded_on: str) -> None:
    reviews.add_review(
        store,
        actor=ACTOR,
        proposal_code=code,
        reviewer_code="rev-1",
        score=9.0,
        recommendation="accept",
    )
    proposals.decide_proposal(store, actor=ACTOR, code=code, decision="accepted")
    allocations.award_allocation(
        store,
        actor=ACTOR,
        proposal_code=code,
        telescope_code="tel-1",
        allocated_hours="10",
    )
    store.conn.execute(
        "UPDATE allocations SET created_at = ? WHERE proposal_code = ?",
        (f"{awarded_on}T00:00:00Z", code),
    )


def _publish(store: Store, code: str, published_on: str, count: int) -> None:
    advance(
        store,
        code,
        ("submitted", "2025-01-10"),
        ("accepted", "2025-06-01"),
        ("published", published_on),
    )
    citations.record_citations(
        store,
        actor=ACTOR,
        code=code,
        citation_count=count,
        source="ads",
        recorded_at="2027-09-01T00:00:00Z",
    )


def seed_impact(store: Store) -> None:
    store.conn.execute(
        "UPDATE allocations SET created_at = '2024-01-31T00:00:00Z' "
        "WHERE proposal_code = 'prop-1'"
    )
    make_institution(store, "other-inst", name="Other Institute")
    make_investigator(store, "pi-2", institution_code="other-inst")
    cycles.create_cycle(
        store,
        actor=ACTOR,
        code="cycle-2027b",
        name="2027B",
        starts_on="2027-08-01",
        ends_on="2028-01-31",
        min_reviews=1,
        max_requested_hours="100",
    )
    cycles.set_cycle_status(store, actor=ACTOR, code="cycle-2027b", status="open")
    _accepted(store, "prop-2", "pi-2")
    _accepted(store, "prop-3", "pi-1")
    cycles.set_cycle_status(store, actor=ACTOR, code="cycle-2027b", status="review")
    _decide_and_award(store, "prop-2", "2025-02-15")
    _decide_and_award(store, "prop-3", "2022-03-10")
    make_publication(store, drafted_on="2024-06-01")
    _publish(store, "pub-1", "2027-08-01", 25)
    make_publication(store, "pub-2", drafted_on="2025-01-01")
    advance(store, "pub-2", ("submitted", "2025-02-01"), ("accepted", "2025-05-01"))
    citations.record_citations(
        store,
        actor=ACTOR,
        code="pub-2",
        citation_count=5,
        source="ads",
        recorded_at="2027-09-01T00:00:00Z",
    )
    make_publication(store, "pub-3", drafted_on="2024-12-01")
    _publish(store, "pub-3", "2026-02-15", 10)
    make_publication(store, "pub-4", drafted_on="2026-01-01")
    citations.record_citations(
        store,
        actor=ACTOR,
        code="pub-4",
        citation_count=100,
        source="manual",
        recorded_at="2027-09-01T00:00:00Z",
    )
    for pub, prop in (
        ("pub-1", "prop-1"),
        ("pub-2", "prop-1"),
        ("pub-3", "prop-2"),
        ("pub-4", "prop-3"),
    ):
        links.link_publication(store, actor=ACTOR, code=pub, kind="proposal", target_code=prop)


def test_impact_report_hand_computed(network_store: Store) -> None:
    seed_impact(network_store)
    report = impact.impact_report(network_store)
    assert report["publications"] == 4
    assert report["published"] == 2 and report["accepted"] == 1
    assert report["impact_bearing"] == 3
    assert report["citations_total"] == 140
    assert report["impact_citations_total"] == 40
    assert report["citations_median_x2"] == 20
    assert report["citations_max"] == 25
    per_cycle = {row["group_code"]: row for row in report["per_cycle"]}  # type: ignore[union-attr]
    assert per_cycle["cycle-2027a"]["publications"] == 2
    assert per_cycle["cycle-2027a"]["published"] == 1
    assert per_cycle["cycle-2027a"]["citations"] == 30
    assert per_cycle["cycle-2027b"]["publications"] == 1
    per_inst = {row["group_code"]: row for row in report["per_institution"]}  # type: ignore[union-attr]
    assert per_inst["astro-inst"]["citations"] == 30
    assert per_inst["other-inst"]["publications"] == 1
    per_tel = report["per_telescope"]
    assert isinstance(per_tel, list) and len(per_tel) == 1
    assert per_tel[0]["group_code"] == "tel-1"
    assert per_tel[0]["publications"] == 3 and per_tel[0]["citations"] == 40
    assert report["accepted_proposals"] == 3
    assert report["accepted_proposals_with_publication_bps"] == 10000
    assert report["accepted_proposals_with_impact_publication"] == 2
    assert report["accepted_proposals_with_impact_publication_bps"] == 6666


def test_time_to_publication_exact_months(network_store: Store) -> None:
    seed_impact(network_store)
    report = impact.time_to_publication(network_store)
    assert report["publications_measured"] == 2
    assert report["median_months_x2"] == 54  # (12 + 42) doubled median
    assert report["min_months"] == 12 and report["max_months"] == 42
    records = report["records"]
    assert isinstance(records, list)
    assert records[0]["code"] == "pub-3"
    assert records[0]["months_to_publication"] == 12
    assert records[0]["remainder_days"] == 0
    assert records[1]["code"] == "pub-1"
    assert records[1]["awarded_on"] == "2024-01-31"
    assert records[1]["months_to_publication"] == 42
    assert records[1]["remainder_days"] == 1
    page = impact.time_to_publication(network_store, limit=1, offset=1)
    assert page["total"] == 2
    assert isinstance(page["records"], list) and page["records"][0]["code"] == "pub-1"


def test_unpublished_allocations_horizon(network_store: Store) -> None:
    seed_impact(network_store)
    report = impact.unpublished_allocations(network_store, older_than_months=36, as_of="2027-03-10")
    assert report["ok"] is False
    assert report["unpublished_allocations"] == 1
    records = report["records"]
    assert isinstance(records, list)
    assert records[0]["proposal_code"] == "prop-3"
    assert records[0]["age_months"] == 60
    assert records[0]["linked_publications"] == 1  # the draft only
    at_horizon = impact.unpublished_allocations(
        network_store, older_than_months=60, as_of="2027-03-10"
    )
    assert at_horizon["ok"] is True and at_horizon["total"] == 0
    with raises_code(ValidationError, "out_of_range"):
        impact.unpublished_allocations(network_store, older_than_months=-1)


def test_impact_empty_database(store: Store) -> None:
    report = impact.impact_report(store)
    assert report["publications"] == 0
    assert report["citations_median_x2"] is None
    assert report["accepted_proposals_with_publication_bps"] == 0
    assert report["per_cycle"] == []
    timing = impact.time_to_publication(store)
    assert timing["median_months_x2"] is None and timing["total"] == 0
    assert impact.unpublished_allocations(store, as_of="2027-01-01")["ok"] is True
