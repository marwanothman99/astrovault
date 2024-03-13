import pytest

from astrovault import reports_billing as billing
from astrovault.errors import NotFoundError, ValidationError
from astrovault.store import Store
from tests.conftest import raises_code
from tests.report_seed import seed_report_scenario


@pytest.fixture()
def seeded(store: Store) -> Store:
    seed_report_scenario(store)
    return store


def test_totals_hand_computed(seeded: Store) -> None:
    totals = billing.billing_report(seeded, as_of="2027-04-15")["totals"]
    assert totals == {
        "invoices": 3,
        "invoiced_cents": 23000,
        "paid_cents": 10000,
        "payments": 3,
        "outstanding_cents": 13000,
        "overdue_invoices": 1,
        "overdue_cents": 5000,
        "draft_invoices": 1,
        "void_invoices": 1,
        "credit_net_minutes": 450,
        "credit_balance_minutes": 450,
        "visitor_programs": 2,
        "visitor_bookings": 7,
        "visitor_seated_party_size": 5,
        "visitor_gross_cents": 11500,
        "visitor_revenue_cents": 6750,
        "visitor_refund_cents": 3500,
    }


def test_sections(seeded: Store) -> None:
    report = billing.billing_report(seeded, as_of="2027-04-15")
    by_inst = {r["institution_code"]: r for r in report["invoices_by_institution"]["records"]}  # type: ignore[index]
    assert by_inst["inst-a"]["invoiced_cents"] == 15000
    assert by_inst["inst-a"]["overdue_cents"] == 5000
    assert by_inst["inst-a"]["void_invoices"] == 1
    assert by_inst["inst-b"]["outstanding_cents"] == 8000
    assert by_inst["inst-b"]["draft_invoices"] == 1
    by_month = {r["month"]: r for r in report["invoices_by_month"]["records"]}  # type: ignore[index]
    assert (by_month["2027-03"]["invoiced_cents"], by_month["2027-03"]["paid_cents"]) == (
        15000,
        9000,
    )
    assert (by_month["2027-04"]["invoiced_cents"], by_month["2027-04"]["paid_cents"]) == (
        8000,
        1000,
    )
    credits = {r["institution_code"]: r for r in report["credits_by_institution"]["records"]}  # type: ignore[index]
    assert credits["inst-a"]["grant_minutes"] == 600
    assert credits["inst-a"]["allocation_charge_minutes"] == -480
    assert credits["inst-a"]["refund_minutes"] == 60
    assert credits["inst-a"]["net_minutes"] == credits["inst-a"]["balance_minutes"] == 390
    assert credits["inst-b"]["net_minutes"] == 60
    visitor = {(r["site_code"], r["kind"]): r for r in report["visitor_by_site_kind"]["records"]}  # type: ignore[index]
    assert visitor[("site-a", "public-night")]["revenue_cents"] == 3750
    assert visitor[("site-a", "public-night")]["refund_cents"] == 2500
    assert visitor[("site-b", "lecture")]["revenue_cents"] == 3000


def test_filters_and_range(seeded: Store) -> None:
    march = billing.billing_report(
        seeded, from_date="2027-03-01", to_date="2027-03-31", as_of="2027-04-15"
    )
    assert march["totals"]["invoiced_cents"] == 15000  # type: ignore[index]
    assert march["totals"]["paid_cents"] == 9000  # type: ignore[index]
    # Outstanding still nets the April payment (paid up to as-of).
    assert march["totals"]["outstanding_cents"] == 5000  # type: ignore[index]
    assert march["totals"]["visitor_programs"] == 1  # type: ignore[index]
    assert march["totals"]["credit_net_minutes"] == 420  # type: ignore[index]
    inst = billing.billing_report(seeded, institution_code="inst-b", as_of="2027-04-15")
    assert inst["totals"]["invoiced_cents"] == 8000  # type: ignore[index]
    assert inst["invoices_by_institution"]["total"] == 1  # type: ignore[index]
    site = billing.billing_report(seeded, site_code="site-b", as_of="2027-04-15")
    assert site["totals"]["visitor_revenue_cents"] == 3000  # type: ignore[index]
    # Before the due date nothing is overdue yet.
    early = billing.billing_report(seeded, as_of="2027-03-31")
    assert early["totals"]["overdue_invoices"] == 0  # type: ignore[index]


def test_unknown_filters_and_empty(seeded: Store) -> None:
    with raises_code(NotFoundError, "institution_not_found", 1):
        billing.billing_report(seeded, institution_code="nowhere")
    with raises_code(NotFoundError, "site_not_found", 1):
        billing.billing_report(seeded, site_code="nowhere")
    with raises_code(ValidationError, "invalid_date_range", 2):
        billing.billing_report(seeded, from_date="2027-04-01", to_date="2027-03-01")
    empty = billing.billing_report(Store(":memory:"), as_of="2027-04-15")
    assert empty["totals"]["invoiced_cents"] == 0  # type: ignore[index]
    assert empty["totals"]["visitor_revenue_cents"] == 0  # type: ignore[index]
    assert empty["invoices_by_month"]["records"] == []  # type: ignore[index]
