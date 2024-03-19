import pytest

from astrovault import reports_observers as observers
from astrovault.declarations import REPORT_CATALOGUE, REPORT_NAMES
from astrovault.errors import NotFoundError
from astrovault.reports_catalogue import report_catalogue
from astrovault.store import Store
from tests.conftest import raises_code
from tests.report_seed import seed_report_scenario


@pytest.fixture()
def seeded(store: Store) -> Store:
    seed_report_scenario(store)
    return store


def test_per_investigator_hand_computed(seeded: Store) -> None:
    report = observers.observers_report(seeded)
    by_code = {r["investigator_code"]: r for r in report["by_investigator"]["records"]}  # type: ignore[index]
    pi1 = by_code["pi-1"]
    assert (pi1["runs"], pi1["completed_runs"], pi1["observed_minutes"]) == (3, 1, 150)
    assert (pi1["targets_observed"], pi1["exposures_captured"]) == (2, 2)
    assert (pi1["proposals_as_pi"], pi1["proposals_as_co_investigator"]) == (3, 1)
    assert pi1["reviews_done"] == 0
    assert pi1["review_score_mean_tenths"] is None
    pi2 = by_code["pi-2"]
    assert (pi2["runs"], pi2["observed_minutes"], pi2["targets_observed"]) == (2, 180, 1)
    assert pi2["review_score_mean_tenths"] == 70
    co1 = by_code["co-1"]
    assert (co1["runs"], co1["cancelled_runs"], co1["proposals_as_co_investigator"]) == (2, 1, 1)
    rev1 = by_code["rev-1"]
    assert (rev1["runs"], rev1["reviews_done"], rev1["review_score_mean_tenths"]) == (0, 4, 78)
    totals = report["totals"]
    assert totals["investigators"] == 4  # type: ignore[index]
    assert totals["runs"] == 7  # type: ignore[index]
    assert totals["distinct_targets_observed"] == 2  # type: ignore[index]
    assert totals["targets_observed"] == 3  # type: ignore[index]
    assert totals["proposals_as_pi"] == 6  # type: ignore[index]
    assert totals["reviews_done"] == 6  # type: ignore[index]


def test_institution_filter_and_range(seeded: Store) -> None:
    inst = observers.observers_report(seeded, institution_code="inst-a")
    assert inst["by_investigator"]["total"] == 2  # type: ignore[index]
    assert inst["totals"]["runs"] == 5  # type: ignore[index]
    march = observers.observers_report(seeded, from_date="2027-03-01", to_date="2027-03-31")
    assert march["totals"]["runs"] == 5  # type: ignore[index]
    # Proposals attributed to March: prop-4 (PI pi-2, co-I pi-1) and the
    # draft prop-5 (PI pi-1); reviews in March are prop-4's two.
    assert march["totals"]["proposals_as_pi"] == 2  # type: ignore[index]
    assert march["totals"]["reviews_done"] == 2  # type: ignore[index]
    with raises_code(NotFoundError, "institution_not_found", 1):
        observers.observers_report(seeded, institution_code="nowhere")


def test_empty_database_and_catalogue() -> None:
    empty = observers.observers_report(Store(":memory:"))
    assert empty["totals"]["investigators"] == 0  # type: ignore[index]
    assert empty["totals"]["runs"] == 0  # type: ignore[index]
    assert empty["by_investigator"]["records"] == []  # type: ignore[index]
    catalogue = report_catalogue(Store(":memory:"))
    assert catalogue["totals"] == {"reports": len(REPORT_CATALOGUE)}
    names = [row["report"] for row in catalogue["reports"]["records"]]  # type: ignore[index]
    assert names == list(REPORT_NAMES)
    for row in catalogue["reports"]["records"]:  # type: ignore[index]
        assert row["summary"]
        assert isinstance(row["filters"], list)
