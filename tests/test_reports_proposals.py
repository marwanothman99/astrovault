import pytest

from astrovault import reports_proposals as props
from astrovault.errors import NotFoundError, ValidationError
from astrovault.store import Store
from tests.conftest import raises_code
from tests.report_seed import seed_report_scenario


@pytest.fixture()
def seeded(store: Store) -> Store:
    seed_report_scenario(store)
    return store


def test_totals_hand_computed(seeded: Store) -> None:
    totals = props.proposals_report(seeded)["totals"]
    assert totals == {
        "total_proposals": 6,
        "draft_proposals": 1,
        "ever_submitted": 5,
        "submitted_proposals": 0,
        "under_review_proposals": 1,
        "accepted_proposals": 2,
        "rejected_proposals": 1,
        "withdrawn_proposals": 1,
        "requested_minutes": 1410,
        "requested_submitted_minutes": 1350,
        "allocated_minutes": 780,
        "review_count": 6,
        "review_score_total": 44,
        "acceptance_rate_bps": 6667,
        "oversubscription_bps": 17308,
        "review_score_min": 4,
        "review_score_max": 10,
        "review_score_mean_tenths": 73,
    }


def test_sections(seeded: Store) -> None:
    report = props.proposals_report(seeded)
    by_cycle = {row["cycle_code"]: row for row in report["by_cycle"]["records"]}  # type: ignore[index]
    assert by_cycle["cyc-1"]["acceptance_rate_bps"] == 5000
    assert by_cycle["cyc-1"]["oversubscription_bps"] == 18500
    assert by_cycle["cyc-1"]["review_score_mean_tenths"] == 70
    assert by_cycle["cyc-2"]["draft_proposals"] == 1
    assert by_cycle["cyc-2"]["requested_submitted_minutes"] == 240
    by_category = {row["science_category"]: row for row in report["by_science_category"]["records"]}  # type: ignore[index]
    assert by_category["exoplanets"]["allocated_minutes"] == 600
    assert by_category["stellar"]["requested_minutes"] == 360
    assert by_category["stellar"]["oversubscription_bps"] == 0  # nothing allocated
    assert by_category["cosmology"]["review_score_mean_tenths"] is None
    assert by_category["cosmology"]["review_score_min"] is None
    by_inst = {row["institution_code"]: row for row in report["by_institution"]["records"]}  # type: ignore[index]
    assert by_inst["inst-a"]["requested_minutes"] == 780
    assert by_inst["inst-b"]["oversubscription_bps"] == 35000
    assert report["reviews_by_recommendation"]["records"] == [  # type: ignore[index]
        {"recommendation": "accept", "reviews": 6}
    ]


def test_cycle_filter_and_date_range(seeded: Store) -> None:
    cyc1 = props.proposals_report(seeded, cycle_code="cyc-1")
    assert cyc1["totals"]["total_proposals"] == 4  # type: ignore[index]
    february = props.proposals_report(seeded, from_date="2027-02-01", to_date="2027-02-28")
    # Submitted in February: prop-1/2/3/6 (prop-4 submitted in March,
    # the draft prop-5 was created in March).
    assert february["totals"]["total_proposals"] == 4  # type: ignore[index]
    march = props.proposals_report(seeded, from_date="2027-03-01", to_date="2027-03-31")
    assert march["totals"]["total_proposals"] == 2  # type: ignore[index]
    assert march["totals"]["draft_proposals"] == 1  # type: ignore[index]
    page = props.proposals_report(seeded, limit=2, offset=2)
    assert page["by_science_category"]["total"] == 4  # type: ignore[index]
    assert len(page["by_science_category"]["records"]) == 2  # type: ignore[index]


def test_unknown_cycle_and_empty_database(seeded: Store, store: Store) -> None:
    with raises_code(NotFoundError, "cycle_not_found", 1):
        props.proposals_report(seeded, cycle_code="nowhere")
    with raises_code(ValidationError, "invalid_date_range", 2):
        props.proposals_report(seeded, from_date="2027-04-01", to_date="2027-03-01")
    empty = props.proposals_report(Store(":memory:"))
    assert empty["totals"]["total_proposals"] == 0  # type: ignore[index]
    assert empty["totals"]["review_score_mean_tenths"] is None  # type: ignore[index]
    assert empty["by_cycle"]["records"] == []  # type: ignore[index]
