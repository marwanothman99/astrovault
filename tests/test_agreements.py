"""Partner agreements, compliance, in-kind contributions, milestones."""

from astrovault.agreements import (
    compliance_report,
    create_agreement,
    get_agreement,
    list_agreements,
    set_agreement_status,
)
from astrovault.allocations import decline_allocation
from astrovault.errors import (
    ConflictError,
    PermissionDeniedError,
    StateError,
    ValidationError,
)
from astrovault.grants import set_grant_status
from astrovault.inkind import (
    create_inkind_contribution,
    get_inkind_contribution,
    list_inkind_contributions,
    receive_inkind_contribution,
    verify_inkind_contribution,
)
from astrovault.milestones import (
    accept_milestone,
    create_milestone,
    get_milestone,
    list_milestones,
    overdue_report,
    return_milestone,
    submit_milestone,
)
from astrovault.store import Store
from tests.conftest import ACTOR, call_with, make_institution, raises_code
from tests.test_grants import seed_grant
from tests.test_runs import seed_network

VERIFIER = "partner-lead"


def make_agreement(store: Store, code: str = "agree-1", **overrides: object) -> dict:
    defaults: dict[str, object] = {
        "code": code,
        "institution_code": "astro-inst",
        "kind": "facility-access",
        "starts_on": "2027-01-01",
        "ends_on": "2027-12-31",
        "guaranteed_minutes_per_cycle": 900,
        "credit_terms": "unused minutes roll one cycle",
    }
    return call_with(store, create_agreement, defaults, overrides)


def seed_agreement(store: Store, *, active: bool = True, **overrides: object) -> dict:
    make_institution(store)
    agreement = make_agreement(store, **overrides)
    if active:
        agreement = set_agreement_status(store, actor=ACTOR, code="agree-1", status="active")
    return agreement


def test_agreement_lifecycle_and_derived_expiry(store: Store) -> None:
    agreement = seed_agreement(store, active=False)
    assert agreement["status"] == "draft" and agreement["effective_status"] == "draft"
    assert agreement["guaranteed_minutes_per_cycle"] == 900
    with raises_code(ValidationError, "invalid_choice", 2):
        make_agreement(store, "agree-2", kind="handshake")
    with raises_code(ValidationError, "invalid_date_range", 2):
        make_agreement(store, "agree-2", ends_on="2026-01-01")
    with raises_code(ValidationError, "out_of_range", 2):
        make_agreement(store, "agree-2", guaranteed_minutes_per_cycle=-1)
    set_agreement_status(store, actor=ACTOR, code="agree-1", status="active")
    live = get_agreement(store, "agree-1", as_of="2027-12-31")
    assert live["effective_status"] == "active" and live["is_expired"] is False
    stale = get_agreement(store, "agree-1", as_of="2028-01-01")
    assert stale["status"] == "active"  # stored status is untouched
    assert stale["effective_status"] == "expired" and stale["is_expired"] is True
    rows, total = list_agreements(store, institution_code="astro-inst", as_of="2028-01-01")
    assert total == 1 and rows[0]["effective_status"] == "expired"
    expired = set_agreement_status(store, actor=ACTOR, code="agree-1", status="expired")
    assert expired["status"] == "expired"
    with raises_code(StateError, "invalid_transition"):
        set_agreement_status(store, actor=ACTOR, code="agree-1", status="active")


def test_agreement_closed_institution_refused(store: Store) -> None:
    from astrovault.people import set_institution_status

    make_institution(store)
    set_institution_status(store, actor=ACTOR, code="astro-inst", status="closed")
    with raises_code(StateError, "institution_closed"):
        make_agreement(store)


def test_compliance_shortfall_against_awards(store: Store) -> None:
    """seed_network awards 10 hours = 600 minutes in cycle-2027a.

    The agreement guarantees 900, so the shortfall is exactly 300.
    """
    allocation_id = seed_network(store)
    make_agreement(store)
    set_agreement_status(store, actor=ACTOR, code="agree-1", status="active")
    report = compliance_report(store, "agree-1")
    assert report["compliant"] is False and report["shortfall_minutes"] == 300
    assert report["cycles"] == [
        {
            "cycle_code": "cycle-2027a",
            "guaranteed_minutes": 900,
            "allocated_minutes": 600,
            "allocation_count": 1,
            "shortfall_minutes": 300,
            "compliant": False,
        }
    ]
    named = compliance_report(store, "agree-1", cycle_code="cycle-2027a")
    assert named["shortfall_minutes"] == 300
    # Declining the award removes it from the counted minutes.
    decline_allocation(store, actor=ACTOR, allocation_id=allocation_id)
    declined = compliance_report(store, "agree-1", cycle_code="cycle-2027a")
    assert declined["cycles"][0]["allocated_minutes"] == 0
    assert declined["shortfall_minutes"] == 900


def test_compliance_met_and_empty_cycle(store: Store) -> None:
    seed_network(store)
    make_agreement(store, guaranteed_minutes_per_cycle=600)
    set_agreement_status(store, actor=ACTOR, code="agree-1", status="active")
    report = compliance_report(store, "agree-1", cycle_code="cycle-2027a")
    assert report["compliant"] is True and report["shortfall_minutes"] == 0
    from astrovault.cycles import create_cycle

    create_cycle(
        store,
        actor=ACTOR,
        code="cycle-2027b",
        name="2027B",
        starts_on="2027-08-01",
        ends_on="2028-01-31",
        max_requested_hours="100",
    )
    empty = compliance_report(store, "agree-1", cycle_code="cycle-2027b")
    assert empty["cycles"][0]["allocated_minutes"] == 0
    assert empty["shortfall_minutes"] == 600 and empty["compliant"] is False
    with raises_code(ValidationError, "invalid_code", 2):
        compliance_report(store, "agree-1", cycle_code="BAD CODE")


def make_contribution(store: Store, code: str = "ink-1", **overrides: object) -> dict:
    defaults: dict[str, object] = {
        "code": code,
        "agreement_code": "agree-1",
        "description": "Detector loan for one season",
        "valued": "2500.00",
        "contributed_on": "2027-03-01",
    }
    return call_with(store, create_inkind_contribution, defaults, overrides)


def test_inkind_lifecycle_and_segregation(store: Store) -> None:
    seed_agreement(store, active=False)
    with raises_code(StateError, "agreement_not_active"):
        make_contribution(store)
    set_agreement_status(store, actor=ACTOR, code="agree-1", status="active")
    with raises_code(ConflictError, "contribution_outside_period"):
        make_contribution(store, contributed_on="2028-02-01")
    pledged = make_contribution(store)
    assert pledged["status"] == "pledged" and pledged["valued_cents"] == 250_000
    assert pledged["recorded_by"] == ACTOR
    with raises_code(StateError, "invalid_transition"):
        verify_inkind_contribution(store, actor=VERIFIER, code="ink-1")
    received = receive_inkind_contribution(store, actor=ACTOR, code="ink-1")
    assert received["status"] == "received" and received["received_at"]
    with raises_code(PermissionDeniedError, "inkind_segregation"):
        verify_inkind_contribution(store, actor=ACTOR, code="ink-1")
    verified = verify_inkind_contribution(store, actor=VERIFIER, code="ink-1")
    assert verified["status"] == "verified" and verified["verified_by"] == VERIFIER
    assert get_inkind_contribution(store, "ink-1")["valued_cents"] == 250_000
    rows, total = list_inkind_contributions(store, agreement_code="agree-1")
    assert total == 1 and rows[0]["code"] == "ink-1"


def make_milestone(store: Store, code: str = "ms-1", **overrides: object) -> dict:
    defaults: dict[str, object] = {
        "code": code,
        "grant_code": "grant-1",
        "title": "First data release",
        "due_on": "2027-06-30",
    }
    return call_with(store, create_milestone, defaults, overrides)


def test_milestone_lifecycle_and_evidence(store: Store) -> None:
    seed_grant(store)
    milestone = make_milestone(store)
    assert milestone["status"] == "pending" and milestone["is_overdue"] is False
    with raises_code(ValidationError, "blank_field", 2):
        submit_milestone(store, actor=ACTOR, code="ms-1")
    submitted = submit_milestone(
        store, actor=ACTOR, code="ms-1", evidence_reference="archive:release-1"
    )
    assert submitted["status"] == "submitted"
    assert submitted["evidence_reference"] == "archive:release-1"
    returned = return_milestone(store, actor=VERIFIER, code="ms-1")
    assert returned["status"] == "pending" and returned["submitted_at"] is None
    # Evidence is kept, so resubmission need not restate it.
    resubmitted = submit_milestone(store, actor=ACTOR, code="ms-1")
    assert resubmitted["evidence_reference"] == "archive:release-1"
    accepted = accept_milestone(store, actor=VERIFIER, code="ms-1")
    assert accepted["status"] == "accepted" and accepted["accepted_by"] == VERIFIER
    with raises_code(StateError, "already_in_state"):
        accept_milestone(store, actor=VERIFIER, code="ms-1")


def test_milestone_overdue_derived_and_report(store: Store) -> None:
    seed_grant(store)
    make_milestone(store, "ms-early", due_on="2027-03-31")
    make_milestone(store, "ms-late", due_on="2027-09-30")
    make_milestone(store, "ms-done", due_on="2027-02-28")
    submit_milestone(store, actor=ACTOR, code="ms-done", evidence_reference="doi:10.1/x")
    accept_milestone(store, actor=VERIFIER, code="ms-done")
    on_due = get_milestone(store, "ms-early", as_of="2027-03-31")
    assert on_due["is_overdue"] is False and on_due["effective_status"] == "pending"
    overdue = get_milestone(store, "ms-early", as_of="2027-04-01")
    assert overdue["is_overdue"] is True and overdue["effective_status"] == "overdue"
    assert overdue["status"] == "pending"  # derived, never stored
    report = overdue_report(store, as_of="2027-04-01")
    assert report["overdue_count"] == 1
    assert [row["code"] for row in report["milestones"]] == ["ms-early"]
    rows, total = list_milestones(store, as_of="2027-10-01", overdue_only=True)
    assert total == 2 and [row["code"] for row in rows] == ["ms-early", "ms-late"]
    rows, total = list_milestones(store, grant_code="grant-1", as_of="2027-04-01")
    assert total == 3
    empty = overdue_report(store, as_of="2027-01-15")
    assert empty["overdue_count"] == 0 and empty["milestones"] == []


def test_grant_completion_gated_on_milestones(store: Store) -> None:
    seed_grant(store)
    make_milestone(store, "ms-1")
    make_milestone(store, "ms-2", due_on="2027-12-31")
    with raises_code(StateError, "grant_milestones_unaccepted") as caught:
        set_grant_status(store, actor=ACTOR, code="grant-1", status="completed")
    assert "2 milestone(s)" in caught.value.message
    submit_milestone(store, actor=ACTOR, code="ms-1", evidence_reference="archive:r1")
    accept_milestone(store, actor=VERIFIER, code="ms-1")
    completed = set_grant_status(
        store,
        actor=ACTOR,
        code="grant-1",
        status="completed",
        override_reason="funder waived the final report",
    )
    assert completed["status"] == "completed"
    assert completed["completion_override_reason"] == "funder waived the final report"
    audit = store.query(
        "SELECT detail FROM audit_log WHERE action = 'grant.status' AND entity_id = 'grant-1' "
        "ORDER BY id DESC LIMIT 1"
    )
    assert (
        "funder waived" in audit[0]["detail"] and '"unaccepted_milestones": 1' in audit[0]["detail"]
    )
    with raises_code(StateError, "grant_not_live"):
        make_milestone(store, "ms-3")


def test_grant_completion_all_accepted(store: Store) -> None:
    seed_grant(store)
    make_milestone(store, "ms-1")
    submit_milestone(store, actor=ACTOR, code="ms-1", evidence_reference="archive:r1")
    accept_milestone(store, actor=VERIFIER, code="ms-1")
    completed = set_grant_status(store, actor=ACTOR, code="grant-1", status="completed")
    assert completed["status"] == "completed" and completed["completion_override_reason"] == ""


def test_milestone_overdue_filters(store: Store) -> None:
    seed_grant(store)
    make_milestone(store, "ms-1", due_on="2027-03-31")
    rows, total = list_milestones(
        store, as_of="2027-04-01", overdue_only=True, grant_code="grant-1"
    )
    assert total == 1 and rows[0]["code"] == "ms-1"
    from astrovault.errors import NotFoundError
    from astrovault.registry_common import Page

    with raises_code(NotFoundError, "grant_not_found"):
        list_milestones(store, as_of="2027-04-01", overdue_only=True, grant_code="ghost")
    with raises_code(ValidationError, "unknown_filter", 2):
        list_milestones(store, as_of="2027-04-01", overdue_only=True, bogus="x")
    rows, total = list_milestones(
        store, Page(status="submitted"), as_of="2027-04-01", overdue_only=True
    )
    assert total == 0 and rows == []
