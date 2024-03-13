import pytest

from astrovault import reports_safety as safety
from astrovault.errors import NotFoundError, ValidationError
from astrovault.store import Store
from tests.conftest import raises_code
from tests.report_seed import seed_report_scenario

AS_OF = "2027-04-03T10:00:00Z"


@pytest.fixture()
def seeded(store: Store) -> Store:
    seed_report_scenario(store)
    return store


def test_totals_hand_computed(seeded: Store) -> None:
    totals = safety.safety_report(seeded, as_of=AS_OF)["totals"]
    assert totals == {
        "incidents": 4,
        "open_incidents": 2,
        "critical_incidents": 1,
        "interlock_engagements": 3,
        "currently_engaged": 1,
        # 150 released + 32 days open (46080) + 60 released.
        "engaged_minutes": 46290,
        "maintenance_windows": 4,
        "live_windows": 2,
        "maintenance_planned_minutes": 1560,
        "readings": 5,
        "breach_readings": 4,
        "breaches": 5,
    }


def test_sections(seeded: Store) -> None:
    report = safety.safety_report(seeded, as_of=AS_OF)
    by_severity = {
        (r["severity"], r["status"]): r["incidents"]
        for r in report["incidents_by_severity_status"]["records"]  # type: ignore[index]
    }
    assert by_severity == {
        ("major", "open"): 1,
        ("minor", "resolved"): 1,
        ("critical", "investigating"): 1,
        ("major", "closed"): 1,
    }
    interlocks = {
        r["interlock_type"]: r
        for r in report["interlocks_by_type_scope"]["records"]  # type: ignore[index]
    }
    assert interlocks["wind-limit"]["engaged_minutes"] == 150
    assert interlocks["manual-hold"]["currently_engaged"] == 1
    assert interlocks["manual-hold"]["engaged_minutes"] == 46080
    maintenance = {
        (r["kind"], r["status"]): r
        for r in report["maintenance_by_kind_status"]["records"]  # type: ignore[index]
    }
    assert maintenance[("preventive", "completed")]["planned_minutes"] == 480
    assert maintenance[("emergency", "active")]["blocking_windows"] == 1
    breaches = {
        (r["site_code"], r["threshold"]): r["breaches"]
        for r in report["breaches_by_site_threshold"]["records"]  # type: ignore[index]
    }
    # At-the-limit reading (2027-03-03) breaches nothing; site-b has no
    # configured thresholds and is judged against the defaults.
    assert breaches == {
        ("site-a", "wind_speed_ms"): 1,
        ("site-a", "humidity_percent"): 1,
        ("site-a", "min_temperature_c"): 0,
        ("site-a", "max_temperature_c"): 1,
        ("site-b", "wind_speed_ms"): 1,
        ("site-b", "humidity_percent"): 0,
        ("site-b", "min_temperature_c"): 1,
        ("site-b", "max_temperature_c"): 0,
    }


def test_site_filter_covers_telescopes_and_instruments(seeded: Store) -> None:
    report = safety.safety_report(seeded, site_code="site-a", as_of=AS_OF)
    assert report["totals"]["incidents"] == 3  # type: ignore[index]
    assert report["totals"]["interlock_engagements"] == 2  # type: ignore[index]
    assert report["totals"]["maintenance_windows"] == 3  # type: ignore[index]
    assert report["totals"]["readings"] == 3  # type: ignore[index]
    assert report["totals"]["breaches"] == 3  # type: ignore[index]


def test_date_range_and_as_of_floor(seeded: Store) -> None:
    march = safety.safety_report(
        seeded, from_date="2027-03-01", to_date="2027-03-31", as_of="2027-03-03T10:00:00Z"
    )
    assert march["totals"]["incidents"] == 2  # type: ignore[index]
    assert march["totals"]["interlock_engagements"] == 2  # type: ignore[index]
    # Open manual-hold: 2027-03-02T10:00 to as-of is exactly one day.
    assert march["totals"]["engaged_minutes"] == 150 + 1440  # type: ignore[index]
    assert march["totals"]["maintenance_windows"] == 2  # type: ignore[index]
    early = safety.safety_report(seeded, as_of="2027-03-01T00:00:00Z")
    # As-of before the open engagement floors its minutes at zero;
    # released interlocks still count their full engaged span.
    assert early["totals"]["engaged_minutes"] == 150 + 60  # type: ignore[index]


def test_unknown_site_and_empty(seeded: Store) -> None:
    with raises_code(NotFoundError, "site_not_found", 1):
        safety.safety_report(seeded, site_code="nowhere")
    with raises_code(ValidationError, "invalid_datetime", 2):
        safety.safety_report(seeded, as_of="soon")
    empty = safety.safety_report(Store(":memory:"), as_of=AS_OF)
    assert empty["totals"]["incidents"] == 0  # type: ignore[index]
    assert empty["totals"]["engaged_minutes"] == 0  # type: ignore[index]
    assert empty["breaches_by_site_threshold"]["records"] == []  # type: ignore[index]
