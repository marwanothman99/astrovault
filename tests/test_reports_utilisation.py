from astrovault import reports_utilisation as util
from astrovault.errors import NotFoundError, ValidationError
from astrovault.reports_common import ReportWindow, basis_points, mean_tenths
from astrovault.store import Store
from tests.conftest import raises_code


def test_basis_points_rounding_and_zero_denominator() -> None:
    assert basis_points(1, 3) == 3333
    assert basis_points(2, 3) == 6667
    assert basis_points(1, 32) == 312  # 312.5 ties to even
    assert basis_points(3, 32) == 938  # 937.5 ties to even
    assert basis_points(5, 0) == 0
    assert basis_points(1410, 780) > 10000  # oversubscription may exceed 100%
    assert mean_tenths(25, 3) == 83
    assert mean_tenths(0, 0) is None


def test_totals_hand_computed(report_store: Store) -> None:
    totals = util.utilisation_report(report_store)["totals"]
    assert totals == {
        "allocated_minutes": 780,
        "total_runs": 7,
        "scheduled_runs": 2,
        "scheduled_minutes": 240,
        "in_progress_runs": 1,
        "in_progress_minutes": 60,
        "completed_runs": 2,
        "completed_minutes": 330,
        "weather_lost_runs": 1,
        "weather_lost_minutes": 120,
        "cancelled_runs": 1,
        "cancelled_minutes": 60,
        "interrupted_runs": 0,
        "interrupted_minutes": 0,
        "terminal_runs": 4,
        "completion_rate_bps": 5000,
        "weather_loss_rate_bps": 2500,
        "actual_vs_allocated_bps": 4231,
    }


def test_sections_by_telescope_site_cycle(report_store: Store) -> None:
    report = util.utilisation_report(report_store)
    by_tel = report["by_telescope"]["records"]  # type: ignore[index]
    assert [row["telescope_code"] for row in by_tel] == ["tel-1", "tel-2"]
    tel1, tel2 = by_tel
    assert (tel1["site_code"], tel1["allocated_minutes"], tel1["total_runs"]) == ("site-a", 480, 4)
    assert tel1["completion_rate_bps"] == 3333
    assert tel1["weather_loss_rate_bps"] == 3333
    assert tel1["actual_vs_allocated_bps"] == 3125
    assert (tel2["allocated_minutes"], tel2["completed_minutes"]) == (300, 180)
    assert tel2["actual_vs_allocated_bps"] == 6000
    by_site = report["by_site"]["records"]  # type: ignore[index]
    assert [(row["site_code"], row["allocated_minutes"]) for row in by_site] == [
        ("site-a", 480),
        ("site-b", 300),
    ]
    by_cycle = report["by_cycle"]["records"]  # type: ignore[index]
    assert [
        (row["cycle_code"], row["allocated_minutes"], row["total_runs"]) for row in by_cycle
    ] == [("cyc-1", 600, 5), ("cyc-2", 180, 2)]
    assert by_cycle[1]["actual_vs_allocated_bps"] == 10000


def test_date_range_inclusive_bounds_run_starts(report_store: Store) -> None:
    march = util.utilisation_report(report_store, window=ReportWindow("2027-03-01", "2027-03-31"))
    # run-7 starts 2027-03-31T23:00 (inside), April runs outside; allocated
    # minutes belong to their cycle and are not date-bounded.
    assert march["totals"]["total_runs"] == 5  # type: ignore[index]
    assert march["totals"]["allocated_minutes"] == 780  # type: ignore[index]
    one_day = util.utilisation_report(report_store, window=ReportWindow("2027-03-01", "2027-03-01"))
    assert one_day["totals"]["total_runs"] == 2  # type: ignore[index]
    april = util.utilisation_report(report_store, window=ReportWindow("2027-04-01"))
    assert april["totals"]["total_runs"] == 2  # type: ignore[index]
    before = util.utilisation_report(report_store, window=ReportWindow(to_date="2027-02-28"))
    assert before["totals"]["total_runs"] == 0  # type: ignore[index]
    assert before["totals"]["completion_rate_bps"] == 0  # type: ignore[index]


def test_filters_and_paging(report_store: Store) -> None:
    site = util.utilisation_report(report_store, site_code="site-a")
    assert site["totals"]["allocated_minutes"] == 480  # type: ignore[index]
    assert site["by_telescope"]["total"] == 1  # type: ignore[index]
    cycle = util.utilisation_report(report_store, cycle_code="cyc-2", telescope_code="tel-2")
    assert cycle["totals"]["total_runs"] == 2  # type: ignore[index]
    page = util.utilisation_report(report_store, window=ReportWindow(limit=1, offset=1))
    assert page["by_telescope"]["total"] == 2  # type: ignore[index]
    assert page["by_telescope"]["records"][0]["telescope_code"] == "tel-2"  # type: ignore[index]
    assert page["by_telescope"]["limit"] == 1  # type: ignore[index]


def test_unknown_filters_and_reversed_range(report_store: Store) -> None:
    with raises_code(NotFoundError, "site_not_found", 1):
        util.utilisation_report(report_store, site_code="nowhere")
    with raises_code(NotFoundError, "telescope_not_found", 1):
        util.utilisation_report(report_store, telescope_code="nowhere")
    with raises_code(NotFoundError, "cycle_not_found", 1):
        util.utilisation_report(report_store, cycle_code="nowhere")
    with raises_code(ValidationError, "invalid_date_range", 2):
        util.utilisation_report(report_store, window=ReportWindow("2027-04-01", "2027-03-01"))
    with raises_code(ValidationError, "invalid_date", 2):
        util.utilisation_report(report_store, window=ReportWindow("March"))
    with raises_code(ValidationError, "out_of_range", 2):
        util.utilisation_report(report_store, window=ReportWindow(limit=0))


def test_empty_database_reports_zeros(store: Store) -> None:
    report = util.utilisation_report(store, window=ReportWindow("2027-03-01", "2027-03-31"))
    assert report["totals"]["allocated_minutes"] == 0  # type: ignore[index]
    assert report["totals"]["total_runs"] == 0  # type: ignore[index]
    for section in ("by_telescope", "by_site", "by_cycle"):
        assert report[section] == {"records": [], "total": 0, "limit": 100, "offset": 0}


def test_merge_totals_skips_absent_rows() -> None:
    from astrovault.reports_common import merge_totals

    assert merge_totals({"a": 1, "b": None}, None, {}, {"c": 3}) == {"a": 1, "c": 3}
