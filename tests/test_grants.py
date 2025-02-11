"""Funding sources, grants, budget caps, expenditures, burn rate."""

import pytest

from astrovault.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    StateError,
    ValidationError,
)
from astrovault.expenditures import (
    approve_expenditure,
    create_expenditure,
    get_expenditure,
    list_expenditures,
    reimburse_expenditure,
    reject_expenditure,
)
from astrovault.funding_sources import (
    create_funding_source,
    get_funding_source,
    list_funding_sources,
    set_funding_source_status,
)
from astrovault.grant_budget import add_budget_line, adjust_budget_line, list_budget_lines
from astrovault.grant_reports import burn_rate_report, whole_months
from astrovault.grants import create_grant, get_grant, list_grants, set_grant_status
from astrovault.store import Store
from tests.conftest import ACTOR, call_with, make_institution, make_investigator, raises_code

APPROVER = "finance-lead"


def seed_people(store: Store) -> None:
    make_institution(store)
    make_investigator(store)


def make_source(store: Store, code: str = "nsf-like", **overrides: object) -> dict:
    defaults: dict[str, object] = {
        "code": code,
        "name": "National Science Foundation",
        "kind": "government",
        "contact_email": "grants@example.org",
    }
    return call_with(store, create_funding_source, defaults, overrides)


def make_grant(store: Store, code: str = "grant-1", **overrides: object) -> dict:
    """A 12,000.00 award for 2027 at 1000 bps overhead (1,200.00)."""
    defaults: dict[str, object] = {
        "code": code,
        "source_code": "nsf-like",
        "title": "Exoplanet survey operations",
        "pi_code": "pi-1",
        "institution_code": "astro-inst",
        "total_amount": "12000.00",
        "starts_on": "2027-01-01",
        "ends_on": "2027-12-31",
        "overhead_bps": 1000,
        "reporting_cadence_months": 6,
    }
    return call_with(store, create_grant, defaults, overrides)


def seed_grant(store: Store, *, active: bool = True) -> dict:
    """People, source, grant, and a 6,000/3,000/1,200 category budget."""
    seed_people(store)
    make_source(store)
    make_grant(store)
    for category, cents in (("personnel", 600_000), ("equipment", 300_000), ("overhead", 120_000)):
        add_budget_line(
            store, actor=ACTOR, grant_code="grant-1", category=category, allocated_cents=cents
        )
    if active:
        return set_grant_status(store, actor=ACTOR, code="grant-1", status="active")
    return get_grant(store, "grant-1")


def make_expenditure(store: Store, code: str = "exp-1", **overrides: object) -> dict:
    defaults: dict[str, object] = {
        "code": code,
        "grant_code": "grant-1",
        "category": "personnel",
        "amount_cents": 300_000,
        "spent_on": "2027-06-15",
        "payee": "Payroll",
        "description": "Researcher salary",
    }
    return call_with(store, create_expenditure, defaults, overrides)


def test_funding_source_lifecycle_and_close_guard(store: Store) -> None:
    seed_people(store)
    source = make_source(store, contact_email="Grants@Example.ORG")
    assert source["status"] == "active" and source["contact_email"] == "grants@example.org"
    with raises_code(ConflictError, "funding_source_exists"):
        make_source(store)
    with raises_code(ValidationError, "invalid_choice", 2):
        make_source(store, "bad-1", kind="lottery")
    with raises_code(ValidationError, "invalid_email", 2):
        make_source(store, "bad-2", contact_email="not-an-email")
    make_grant(store)
    with raises_code(StateError, "funding_source_has_live_grants"):
        set_funding_source_status(store, actor=ACTOR, code="nsf-like", status="closed")
    set_grant_status(store, actor=ACTOR, code="grant-1", status="terminated")
    closed = set_funding_source_status(store, actor=ACTOR, code="nsf-like", status="closed")
    assert closed["status"] == "closed"
    with raises_code(StateError, "funding_source_closed"):
        make_grant(store, "grant-2")
    reopened = set_funding_source_status(store, actor=ACTOR, code="nsf-like", status="active")
    assert reopened["status"] == "active"
    assert get_funding_source(store, "nsf-like")["kind"] == "government"
    rows, total = list_funding_sources(store, kind="government")
    assert total == 1 and rows[0]["code"] == "nsf-like"
    rows, total = list_funding_sources(store, kind="industry")
    assert total == 0 and rows == []


def test_grant_creation_rules(store: Store) -> None:
    seed_people(store)
    make_institution(store, "other-inst", name="Other Institute")
    make_source(store)
    grant = make_grant(store)
    assert grant["status"] == "draft"
    assert grant["total_amount_cents"] == 1_200_000 and grant["total_amount"] == "12000.00"
    assert grant["allocated_cents"] == 0 and grant["unallocated_cents"] == 1_200_000
    assert grant["overhead_expected_cents"] == 120_000 and grant["overhead_ok"] is False
    with raises_code(ConflictError, "grant_pi_institution_mismatch"):
        make_grant(store, "grant-2", institution_code="other-inst")
    with raises_code(NotFoundError, "funding_source_not_found"):
        make_grant(store, "grant-2", source_code="ghost")
    with raises_code(ValidationError, "invalid_date_range", 2):
        make_grant(store, "grant-2", ends_on="2026-12-31")
    with raises_code(ValidationError, "fractional_cents", 2):
        make_grant(store, "grant-2", total_amount="10.005")
    with raises_code(ValidationError, "ambiguous_quantity", 2):
        make_grant(store, "grant-2", total_amount_cents=100)
    with raises_code(ValidationError, "out_of_range", 2):
        make_grant(store, "grant-2", total_amount=None, total_amount_cents=0)
    with raises_code(ValidationError, "out_of_range", 2):
        make_grant(store, "grant-2", overhead_bps=10_001)
    with raises_code(ValidationError, "out_of_range", 2):
        make_grant(store, "grant-2", reporting_cadence_months=0)
    cents = make_grant(store, "grant-3", total_amount=None, total_amount_cents=500)
    assert cents["total_amount_cents"] == 500
    rows, total = list_grants(store, source_code="nsf-like")
    assert total == 2 and {row["code"] for row in rows} == {"grant-1", "grant-3"}
    assert get_grant(store, "grant-1")["reporting_cadence_months"] == 6


def test_budget_caps_and_overhead_check(store: Store) -> None:
    grant = seed_grant(store, active=False)
    assert grant["allocated_cents"] == 1_020_000 and grant["unallocated_cents"] == 180_000
    assert grant["overhead_ok"] is True and grant["budget_line_count"] == 3
    with raises_code(ConflictError, "budget_line_exists"):
        add_budget_line(
            store, actor=ACTOR, grant_code="grant-1", category="personnel", allocated_cents=1
        )
    with raises_code(ConflictError, "budget_over_allocated") as caught:
        add_budget_line(
            store, actor=ACTOR, grant_code="grant-1", category="travel", allocated_cents=180_001
        )
    assert "180000 cents unallocated" in caught.value.message
    travel = add_budget_line(
        store, actor=ACTOR, grant_code="grant-1", category="travel", allocated="1800.00"
    )
    assert travel["allocated_cents"] == 180_000
    assert get_grant(store, "grant-1")["unallocated_cents"] == 0
    with raises_code(ConflictError, "overhead_mismatch") as caught:
        adjust_budget_line(
            store, actor=ACTOR, grant_code="grant-1", category="overhead", allocated_cents=119_999
        )
    assert "120000 cents" in caught.value.message
    with raises_code(NotFoundError, "budget_line_not_found"):
        adjust_budget_line(
            store, actor=ACTOR, grant_code="grant-1", category="computing", allocated_cents=1
        )
    adjusted = adjust_budget_line(
        store, actor=ACTOR, grant_code="grant-1", category="travel", allocated_cents=100_000
    )
    assert adjusted["allocated_cents"] == 100_000
    rows, total = list_budget_lines(store, grant_code="grant-1")
    assert total == 4
    assert [row["category"] for row in rows] == ["equipment", "overhead", "personnel", "travel"]
    with raises_code(ValidationError, "invalid_choice", 2):
        add_budget_line(
            store, actor=ACTOR, grant_code="grant-1", category="parties", allocated_cents=1
        )


def test_grant_activation_requires_budget(store: Store) -> None:
    seed_people(store)
    make_source(store)
    make_grant(store)
    with raises_code(StateError, "grant_without_budget"):
        set_grant_status(store, actor=ACTOR, code="grant-1", status="active")
    with raises_code(ValidationError, "override_reason_not_applicable", 2):
        set_grant_status(
            store, actor=ACTOR, code="grant-1", status="terminated", override_reason="why"
        )
    add_budget_line(store, actor=ACTOR, grant_code="grant-1", category="other", allocated_cents=1)
    assert set_grant_status(store, actor=ACTOR, code="grant-1", status="active")["status"] == (
        "active"
    )
    with raises_code(StateError, "invalid_transition"):
        set_grant_status(store, actor=ACTOR, code="grant-1", status="draft")


def test_expenditure_recording_rules(store: Store) -> None:
    seed_grant(store, active=False)
    with raises_code(StateError, "grant_not_active"):
        make_expenditure(store)
    set_grant_status(store, actor=ACTOR, code="grant-1", status="active")
    with raises_code(NotFoundError, "budget_line_not_found"):
        make_expenditure(store, category="travel")
    with raises_code(ConflictError, "expenditure_outside_period"):
        make_expenditure(store, spent_on="2028-01-15")
    outside = make_expenditure(
        store,
        "exp-late",
        spent_on="2028-01-15",
        period_override_reason="final invoice arrived late",
    )
    assert outside["period_override_reason"] == "final invoice arrived late"
    audit = store.query(
        "SELECT detail FROM audit_log WHERE action = 'expenditure.create' "
        "AND entity_id = 'exp-late'"
    )
    assert "final invoice arrived late" in audit[0]["detail"]
    with raises_code(ValidationError, "out_of_range", 2):
        make_expenditure(store, "exp-zero", amount_cents=0)
    row = make_expenditure(store)
    assert row["status"] == "recorded" and row["recorded_by"] == ACTOR
    assert get_expenditure(store, "exp-1")["payee"] == "Payroll"
    rows, total = list_expenditures(store, grant_code="grant-1", category="personnel")
    assert total == 2 and len(rows) == 2


def test_expenditure_approval_segregation_and_cap(store: Store) -> None:
    seed_grant(store)
    make_expenditure(store, "exp-1", amount_cents=400_000)
    make_expenditure(store, "exp-2", amount_cents=300_000)
    with raises_code(PermissionDeniedError, "expenditure_segregation"):
        approve_expenditure(store, actor=ACTOR, code="exp-1")
    with raises_code(PermissionDeniedError, "expenditure_segregation"):
        reject_expenditure(store, actor=ACTOR, code="exp-1", reason="no")
    approved = approve_expenditure(store, actor=APPROVER, code="exp-1")
    assert approved["status"] == "approved" and approved["approved_by"] == APPROVER
    # Personnel allocated 600,000; 400,000 counted; exp-2 wants 300,000.
    with raises_code(ConflictError, "expenditure_exceeds_allocation") as caught:
        approve_expenditure(store, actor=APPROVER, code="exp-2")
    assert "200000 remaining" in caught.value.message
    # The line cannot shrink below counted spending either.
    with raises_code(ConflictError, "budget_below_spent"):
        adjust_budget_line(
            store, actor=ACTOR, grant_code="grant-1", category="personnel", allocated_cents=399_999
        )
    with raises_code(ValidationError, "blank_field", 2):
        reject_expenditure(store, actor=APPROVER, code="exp-2", reason=" ")
    rejected = reject_expenditure(store, actor=APPROVER, code="exp-2", reason="duplicate claim")
    assert rejected["status"] == "rejected" and rejected["rejection_reason"] == "duplicate claim"
    with raises_code(StateError, "invalid_transition"):
        approve_expenditure(store, actor=APPROVER, code="exp-2")
    reimbursed = reimburse_expenditure(store, actor=APPROVER, code="exp-1")
    assert reimbursed["status"] == "reimbursed" and reimbursed["reimbursed_by"] == APPROVER
    with raises_code(StateError, "already_in_state"):
        reimburse_expenditure(store, actor=APPROVER, code="exp-1")


def test_burn_rate_hand_computed(store: Store) -> None:
    """Personnel: 600k allocated, 300k counted by 2027-07-01.

    Elapsed Jan 1 -> Jul 1 is 181 days and 6 whole months of 12.
    Remaining 300k at 300k/181 days lasts ceil(300000*181/300000) =
    181 more days: Jul 1 + 181 days = Dec 29, before Dec 31, so the
    line (and grant) is at risk. Equipment spent nothing: no
    projection, not at risk. A recorded 50k is pending, not spent.
    """
    seed_grant(store)
    make_expenditure(store, "exp-1", amount_cents=300_000)
    approve_expenditure(store, actor=APPROVER, code="exp-1")
    make_expenditure(store, "exp-pending", amount_cents=50_000)
    report = burn_rate_report(store, "grant-1", as_of="2027-07-01")
    assert report["months_total"] == 12
    assert report["months_elapsed"] == 6 and report["months_remaining"] == 6
    assert report["time_elapsed_bps"] == 5000
    assert report["overhead_ok"] is True and report["unallocated_cents"] == 180_000
    by_category = {line["category"]: line for line in report["categories"]}
    personnel = by_category["personnel"]
    assert personnel["allocated_cents"] == 600_000
    assert personnel["spent_cents"] == 300_000 and personnel["pending_cents"] == 50_000
    assert personnel["remaining_cents"] == 300_000 and personnel["spent_bps"] == 5000
    assert personnel["projected_exhaustion_on"] == "2027-12-29"
    assert personnel["at_risk"] is True
    equipment = by_category["equipment"]
    assert equipment["spent_cents"] == 0 and equipment["projected_exhaustion_on"] is None
    assert equipment["at_risk"] is False
    totals = report["totals"]
    assert totals["allocated_cents"] == 1_020_000 and totals["spent_cents"] == 300_000
    assert totals["pending_cents"] == 50_000 and totals["remaining_cents"] == 720_000
    assert report["at_risk"] is True


def test_burn_rate_edges(store: Store) -> None:
    seed_grant(store)
    before = burn_rate_report(store, "grant-1", as_of="2026-12-01")
    assert before["months_elapsed"] == 0 and before["months_remaining"] == 12
    assert before["at_risk"] is False
    assert all(line["projected_exhaustion_on"] is None for line in before["categories"])
    # Spend the whole equipment line early: exhausted, at risk.
    make_expenditure(store, "exp-eq", category="equipment", amount_cents=300_000)
    approve_expenditure(store, actor=APPROVER, code="exp-eq")
    report = burn_rate_report(store, "grant-1", as_of="2027-03-01")
    equipment = next(line for line in report["categories"] if line["category"] == "equipment")
    assert equipment["remaining_cents"] == 0 and equipment["spent_bps"] == 10_000
    assert equipment["projected_exhaustion_on"] == "2027-03-01"
    assert equipment["at_risk"] is True and report["at_risk"] is True
    after = burn_rate_report(store, "grant-1", as_of="2028-06-01")
    assert after["months_elapsed"] == 12 and after["months_remaining"] == 0


def test_whole_months_calendar_arithmetic() -> None:
    from datetime import date

    assert whole_months(date(2027, 1, 15), date(2027, 2, 14)) == 0
    assert whole_months(date(2027, 1, 15), date(2027, 2, 15)) == 1
    assert whole_months(date(2027, 1, 1), date(2028, 1, 1)) == 12
    assert whole_months(date(2027, 6, 1), date(2027, 1, 1)) == 0
    assert whole_months(date(2027, 1, 31), date(2027, 2, 28)) == 0


@pytest.mark.parametrize("kind", ["government", "foundation", "industry", "internal", "in-kind"])
def test_funding_source_kinds(store: Store, kind: str) -> None:
    assert make_source(store, f"src-{kind}", kind=kind)["kind"] == kind


def test_grant_pi_must_be_active(store: Store) -> None:
    from astrovault.people import set_investigator_status

    seed_people(store)
    make_source(store)
    set_investigator_status(store, actor=ACTOR, code="pi-1", status="suspended")
    with raises_code(ConflictError, "pi_not_active"):
        make_grant(store)


def test_burn_rate_over_spent_line_flagged(store: Store) -> None:
    """Legacy/corrupt counted spending beyond a line still reports risk."""
    seed_grant(store)
    store.conn.execute(
        "INSERT INTO expenditures(code, grant_code, category, amount_cents, spent_on, "
        "payee, description, status, recorded_by, approved_by, created_at, updated_at) "
        "VALUES ('exp-raw', 'grant-1', 'travel', 100, '2027-02-01', 'X', 'Y', "
        "'approved', 'a', 'b', 't', 't')"
    )
    # No travel budget line exists, so the category join hides it; add
    # the line at zero to surface the over-spent state.
    add_budget_line(store, actor=ACTOR, grant_code="grant-1", category="travel", allocated_cents=0)
    report = burn_rate_report(store, "grant-1", as_of="2027-03-01")
    travel = next(line for line in report["categories"] if line["category"] == "travel")
    assert travel["remaining_cents"] == -100 and travel["at_risk"] is True
    assert travel["projected_exhaustion_on"] == "2027-03-01"
    assert report["at_risk"] is True


def test_list_parent_must_exist(store: Store) -> None:
    seed_grant(store)
    with raises_code(NotFoundError, "funding_source_not_found"):
        list_grants(store, source_code="ghost")
    with raises_code(NotFoundError, "grant_not_found"):
        list_budget_lines(store, grant_code="ghost")
    with raises_code(NotFoundError, "grant_not_found"):
        list_expenditures(store, grant_code="ghost")
