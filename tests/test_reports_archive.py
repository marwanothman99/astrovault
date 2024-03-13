import pytest

from astrovault import reports_archive as arch
from astrovault.archive_reports import embargo_report
from astrovault.errors import ValidationError
from astrovault.store import Store
from tests.conftest import raises_code
from tests.report_seed import seed_report_scenario


@pytest.fixture()
def seeded(store: Store) -> Store:
    seed_report_scenario(store)
    return store


def test_totals_and_embargo_as_of(seeded: Store) -> None:
    report = arch.archive_report(seeded, as_of="2027-03-31")
    assert report["totals"] == {
        "products": 5,
        "bytes": 4500,
        "public_count": 2,
        "public_bytes": 2500,
        "embargoed_count": 2,
        "embargoed_bytes": 1700,
        "withdrawn_count": 1,
        "withdrawn_bytes": 300,
        "archived_count": 2,
        "archived_bytes": 3000,
        "locations": 2,
        "capacity_bytes": 15000,
        "used_bytes": 3000,
    }
    later = arch.archive_report(seeded, as_of="2028-01-01")
    assert later["totals"]["public_count"] == 4  # type: ignore[index]
    assert later["totals"]["embargoed_count"] == 0  # type: ignore[index]
    # The older archive embargo surface agrees by construction.
    assert embargo_report(seeded, on_date="2027-03-31") == {
        "on_date": "2027-03-31",
        "public_count": 2,
        "embargoed_count": 2,
        "withdrawn_count": 1,
        "public_bytes": 2500,
        "embargoed_bytes": 1700,
        "total_count": 5,
    }


def test_sections(seeded: Store) -> None:
    report = arch.archive_report(seeded, as_of="2027-03-31")
    by_type = {row["product_type"]: row for row in report["by_type"]["records"]}  # type: ignore[index]
    assert (by_type["raw"]["products"], by_type["raw"]["bytes"]) == (2, 3000)
    assert by_type["raw"]["embargoed_count"] == 1
    assert by_type["catalogue"]["withdrawn_count"] == 1
    by_status = {row["status"]: row for row in report["by_status"]["records"]}  # type: ignore[index]
    assert by_status["archived"]["bytes"] == 3000
    assert by_status["validated"]["public_count"] == 1
    by_location = {row["location_code"]: row for row in report["by_location"]["records"]}  # type: ignore[index]
    assert by_location["tape-1"]["products"] == 1
    assert by_location["tape-1"]["capacity_bytes"] == 10000
    assert by_location["disk-1"]["used_bytes"] == 2000
    assert by_location["unassigned"]["products"] == 3
    assert by_location["unassigned"]["bytes"] == 1500
    assert by_location["unassigned"]["capacity_bytes"] is None
    growth = report["growth_by_month"]["records"]  # type: ignore[index]
    assert growth == [
        {
            "month": "2027-03",
            "products": 2,
            "bytes": 1500,
            "cumulative_products": 2,
            "cumulative_bytes": 1500,
        },
        {
            "month": "2027-04",
            "products": 3,
            "bytes": 3000,
            "cumulative_products": 5,
            "cumulative_bytes": 4500,
        },
    ]


def test_date_range_bounds_creation(seeded: Store) -> None:
    march = arch.archive_report(
        seeded, from_date="2027-03-01", to_date="2027-03-31", as_of="2027-03-31"
    )
    assert march["totals"]["products"] == 2  # type: ignore[index]
    assert march["totals"]["bytes"] == 1500  # type: ignore[index]
    assert march["growth_by_month"]["total"] == 1  # type: ignore[index]
    # Locations still listed even with no in-range products there.
    locations = {row["location_code"] for row in march["by_location"]["records"]}  # type: ignore[index]
    assert locations == {"tape-1", "disk-1", "unassigned"}
    with raises_code(ValidationError, "invalid_date_range", 2):
        arch.archive_report(seeded, from_date="2027-04-01", to_date="2027-03-01")
    with raises_code(ValidationError, "invalid_date", 2):
        arch.archive_report(seeded, as_of="soon")


def test_empty_database_reports_zeros() -> None:
    report = arch.archive_report(Store(":memory:"), as_of="2027-03-31")
    assert report["totals"]["products"] == 0  # type: ignore[index]
    assert report["totals"]["bytes"] == 0  # type: ignore[index]
    assert report["by_type"]["records"] == []  # type: ignore[index]
    assert report["by_location"]["records"] == []  # type: ignore[index]
    assert report["growth_by_month"]["records"] == []  # type: ignore[index]
