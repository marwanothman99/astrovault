"""Partner agreements, compliance, in-kind contributions, milestones."""

from astrovault import errors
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
    NotFoundError,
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
from tests.conftest import ACTOR, call_with, make_cycle, make_institution, raises_code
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
    with raises_code(errors.StateError, "invalid_transition"):
        set_agreement_status(store, actor=ACTOR, code="agree-1", status="active")


def test_agreement_closed_institution_refused(store: Store) -> None:
    from astrovault.people import set_institution_status

    make_institution(store)
    set_institution_status(store, actor=ACTOR, code="astro-inst", status="closed")
    with raises_code(errors.StateError, "institution_closed"):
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


def test_compliance_met_and_empty_cycle(network_store: Store) -> None:
    make_agreement(network_store, guaranteed_minutes_per_cycle=600)
    set_agreement_status(network_store, actor=ACTOR, code="agree-1", status="active")
    report = compliance_report(network_store, "agree-1", cycle_code="cycle-2027a")
    assert report["compliant"] is True and report["shortfall_minutes"] == 0
    make_cycle(network_store)
    empty = compliance_report(network_store, "agree-1", cycle_code="cycle-2027b")
    assert empty["cycles"][0]["allocated_minutes"] == 0
    assert empty["shortfall_minutes"] == 600 and empty["compliant"] is False
    with raises_code(ValidationError, "invalid_code", 2):
        compliance_report(network_store, "agree-1", cycle_code="BAD CODE")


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
    with raises_code(errors.StateError, "agreement_not_active"):
        make_contribution(store)
    set_agreement_status(store, actor=ACTOR, code="agree-1", status="active")
    with raises_code(ConflictError, "contribution_outside_period"):
        make_contribution(store, contributed_on="2028-02-01")
    pledged = make_contribution(store)
    assert pledged["status"] == "pledged" and pledged["valued_cents"] == 250_000
    assert pledged["recorded_by"] == ACTOR
    with raises_code(errors.StateError, "invalid_transition"):
        verify_inkind_contribution(store, actor=VERIFIER, code="ink-1")
    received = receive_inkind_contribution(store, actor=ACTOR, code="ink-1")
    assert received["status"] == "received" and received["received_at"]
    with raises_code(errors.PermissionDeniedError, "inkind_segregation"):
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


def test_milestone_lifecycle_and_evidence(grant_store: Store) -> None:
    milestone = make_milestone(grant_store)
    assert milestone["status"] == "pending" and milestone["is_overdue"] is False
    with raises_code(ValidationError, "blank_field", 2):
        submit_milestone(grant_store, actor=ACTOR, code="ms-1")
    submitted = submit_milestone(
        grant_store, actor=ACTOR, code="ms-1", evidence_reference="archive:release-1"
    )
    assert submitted["status"] == "submitted"
    assert submitted["evidence_reference"] == "archive:release-1"
    returned = return_milestone(grant_store, actor=VERIFIER, code="ms-1")
    assert returned["status"] == "pending" and returned["submitted_at"] is None
    # Evidence is kept, so resubmission need not restate it.
    resubmitted = submit_milestone(grant_store, actor=ACTOR, code="ms-1")
    assert resubmitted["evidence_reference"] == "archive:release-1"
    accepted = accept_milestone(grant_store, actor=VERIFIER, code="ms-1")
    assert accepted["status"] == "accepted" and accepted["accepted_by"] == VERIFIER
    with raises_code(errors.StateError, "already_in_state"):
        accept_milestone(grant_store, actor=VERIFIER, code="ms-1")


def test_milestone_overdue_derived_and_report(grant_store: Store) -> None:
    make_milestone(grant_store, "ms-early", due_on="2027-03-31")
    make_milestone(grant_store, "ms-late", due_on="2027-09-30")
    make_milestone(grant_store, "ms-done", due_on="2027-02-28")
    submit_milestone(grant_store, actor=ACTOR, code="ms-done", evidence_reference="doi:10.1/x")
    accept_milestone(grant_store, actor=VERIFIER, code="ms-done")
    on_due = get_milestone(grant_store, "ms-early", as_of="2027-03-31")
    assert on_due["is_overdue"] is False and on_due["effective_status"] == "pending"
    overdue = get_milestone(grant_store, "ms-early", as_of="2027-04-01")
    assert overdue["is_overdue"] is True and overdue["effective_status"] == "overdue"
    assert overdue["status"] == "pending"  # derived, never stored
    report = overdue_report(grant_store, as_of="2027-04-01")
    assert report["overdue_count"] == 1
    assert [row["code"] for row in report["milestones"]] == ["ms-early"]
    rows, total = list_milestones(grant_store, as_of="2027-10-01", overdue_only=True)
    assert total == 2 and [row["code"] for row in rows] == ["ms-early", "ms-late"]
    rows, total = list_milestones(grant_store, grant_code="grant-1", as_of="2027-04-01")
    assert total == 3
    empty = overdue_report(grant_store, as_of="2027-01-15")
    assert empty["overdue_count"] == 0 and empty["milestones"] == []


def test_grant_completion_gated_on_milestones(grant_store: Store) -> None:
    make_milestone(grant_store, "ms-1")
    make_milestone(grant_store, "ms-2", due_on="2027-12-31")
    with raises_code(errors.StateError, "grant_milestones_unaccepted") as caught:
        set_grant_status(grant_store, actor=ACTOR, code="grant-1", status="completed")
    assert "2 milestone(s)" in caught.value.message
    submit_milestone(grant_store, actor=ACTOR, code="ms-1", evidence_reference="archive:r1")
    accept_milestone(grant_store, actor=VERIFIER, code="ms-1")
    completed = set_grant_status(
        grant_store,
        actor=ACTOR,
        code="grant-1",
        status="completed",
        override_reason="funder waived the final report",
    )
    assert completed["status"] == "completed"
    assert completed["completion_override_reason"] == "funder waived the final report"
    audit = grant_store.query(
        "SELECT detail FROM audit_log WHERE action = 'grant.status' AND entity_id = 'grant-1' "
        "ORDER BY id DESC LIMIT 1"
    )
    assert (
        "funder waived" in audit[0]["detail"] and '"unaccepted_milestones": 1' in audit[0]["detail"]
    )
    with raises_code(errors.StateError, "grant_not_live"):
        make_milestone(grant_store, "ms-3")


def test_grant_completion_all_accepted(grant_store: Store) -> None:
    make_milestone(grant_store, "ms-1")
    submit_milestone(grant_store, actor=ACTOR, code="ms-1", evidence_reference="archive:r1")
    accept_milestone(grant_store, actor=VERIFIER, code="ms-1")
    completed = set_grant_status(grant_store, actor=ACTOR, code="grant-1", status="completed")
    assert completed["status"] == "completed" and completed["completion_override_reason"] == ""


def test_milestone_overdue_filters(grant_store: Store) -> None:
    make_milestone(grant_store, "ms-1", due_on="2027-03-31")
    rows, total = list_milestones(
        grant_store, as_of="2027-04-01", overdue_only=True, grant_code="grant-1"
    )
    assert total == 1 and rows[0]["code"] == "ms-1"
    from astrovault.registry_common import Page

    with raises_code(NotFoundError, "grant_not_found"):
        list_milestones(grant_store, as_of="2027-04-01", overdue_only=True, grant_code="ghost")
    with raises_code(ValidationError, "unknown_filter", 2):
        list_milestones(grant_store, as_of="2027-04-01", overdue_only=True, bogus="x")
    rows, total = list_milestones(
        grant_store, Page(status="submitted"), as_of="2027-04-01", overdue_only=True
    )
    assert total == 0 and rows == []


def test_agreement_summary_and_inkind_totals(network_store: Store) -> None:
    from astrovault.agreements import agreement_summary, inkind_totals

    make_agreement(network_store)
    set_agreement_status(network_store, actor=ACTOR, code="agree-1", status="active")
    make_contribution(network_store, "ink-1", valued_cents=100_000, valued=None)
    make_contribution(network_store, "ink-2", valued_cents=50_000, valued=None)
    receive_inkind_contribution(network_store, actor=ACTOR, code="ink-1")
    verify_inkind_contribution(network_store, actor=VERIFIER, code="ink-1")
    totals = inkind_totals(network_store, "agree-1")
    assert totals["pledged_cents"] == 50_000
    assert totals["received_cents"] == 0
    assert totals["verified_cents"] == 100_000
    assert totals["contribution_count"] == 2
    compliance = compliance_report(network_store, "agree-1")
    assert compliance["inkind"]["verified_cents"] == 100_000
    summary = agreement_summary(network_store, as_of="2027-06-01")
    assert summary["agreement_count"] == 1
    assert summary["active_count"] == 1 and summary["expired_count"] == 0
    assert summary["guaranteed_minutes_per_cycle_total"] == 900
    assert summary["inkind_verified_cents"] == 100_000
    row = summary["agreements"][0]
    assert row["allocated_minutes_total"] == 600
    assert row["inkind_pledged_cents"] == 50_000
    assert row["effective_status"] == "active"
    stale = agreement_summary(network_store, as_of="2028-02-01")
    assert stale["active_count"] == 0 and stale["expired_count"] == 1
    assert stale["guaranteed_minutes_per_cycle_total"] == 0


def test_milestone_summary_counts(grant_store: Store) -> None:
    from astrovault.milestones import milestone_summary

    make_milestone(grant_store, "ms-old", due_on="2027-03-31")
    make_milestone(grant_store, "ms-next", due_on="2027-09-30")
    make_milestone(grant_store, "ms-done", due_on="2027-02-28")
    submit_milestone(grant_store, actor=ACTOR, code="ms-done", evidence_reference="doi:10.1/y")
    accept_milestone(grant_store, actor=VERIFIER, code="ms-done")
    submit_milestone(grant_store, actor=ACTOR, code="ms-next", evidence_reference="archive:draft")
    summary = milestone_summary(grant_store, grant_code="grant-1", as_of="2027-07-01")
    assert summary["total"] == 3
    assert summary["pending"] == 1 and summary["submitted"] == 1
    assert summary["accepted"] == 1 and summary["overdue"] == 1
    assert summary["accepted_bps"] == 3333
    assert summary["next_due"]["code"] == "ms-next"
    assert summary["next_due"]["due_on"] == "2027-09-30"
    whole = milestone_summary(grant_store, as_of="2027-07-01")
    assert whole["grant_code"] is None and whole["total"] == 3
    empty = milestone_summary(grant_store, as_of="2026-01-01")
    assert empty["overdue"] == 0 and empty["next_due"]["code"] == "ms-old"
    with raises_code(NotFoundError, "grant_not_found"):
        milestone_summary(grant_store, grant_code="ghost")


def test_milestone_days_overdue_exact(grant_store: Store) -> None:
    make_milestone(grant_store, "ms-1", due_on="2027-03-31")
    # Mar 31 -> Jul 1 is 92 days overdue.
    late = get_milestone(grant_store, "ms-1", as_of="2027-07-01")
    assert late["days_overdue"] == 92 and late["days_until_due"] == 0
    early = get_milestone(grant_store, "ms-1", as_of="2027-03-01")
    assert early["days_overdue"] == 0 and early["days_until_due"] == 30
    on_day = get_milestone(grant_store, "ms-1", as_of="2027-03-31")
    assert on_day["is_overdue"] is False and on_day["days_until_due"] == 0
    report = overdue_report(grant_store, as_of="2027-07-01")
    assert report["milestones"][0]["days_overdue"] == 92


def test_agreement_days_until_expiry_exact(agreement_store: Store) -> None:
    # Dec 31 minus Jul 1 is 183 days remaining in 2027.
    live = get_agreement(agreement_store, "agree-1", as_of="2027-07-01")
    assert live["days_until_expiry"] == 183 and live["days_expired"] == 0
    assert live["is_expired"] is False
    # Jan 31 2028 is 31 days past the Dec 31 end date.
    gone = get_agreement(agreement_store, "agree-1", as_of="2028-01-31")
    assert gone["days_expired"] == 31 and gone["days_until_expiry"] == 0
    assert gone["effective_status"] == "expired"
    last_day = get_agreement(agreement_store, "agree-1", as_of="2027-12-31")
    assert last_day["is_expired"] is False and last_day["days_until_expiry"] == 0


def test_expiring_agreements_window(agreement_store: Store) -> None:
    from astrovault.agreements import expiring_agreements

    make_agreement(agreement_store, "agree-late", ends_on="2028-12-31")
    set_agreement_status(agreement_store, actor=ACTOR, code="agree-late", status="active")
    make_agreement(agreement_store, "agree-draft", ends_on="2027-08-31")
    # Jul 1 + 90 days = Sep 29: agree-1 (Dec 31) is outside.
    report = expiring_agreements(agreement_store, as_of="2027-07-01", within_days=90)
    assert report["horizon_on"] == "2027-09-29"
    assert report["expiring_count"] == 0 and report["agreements"] == []
    # Jul 1 + 183 days = Dec 31: agree-1 lands exactly on the horizon.
    wide = expiring_agreements(agreement_store, as_of="2027-07-01", within_days=183)
    assert wide["expiring_count"] == 1
    assert wide["agreements"][0]["code"] == "agree-1"
    assert wide["agreements"][0]["days_until_expiry"] == 183
    assert wide["guaranteed_minutes_at_risk"] == 900
    # After expiry it leaves the watch-list.
    after = expiring_agreements(agreement_store, as_of="2028-01-01", within_days=365)
    assert [row["code"] for row in after["agreements"]] == ["agree-late"]
    with raises_code(ValidationError, "out_of_range", 2):
        expiring_agreements(agreement_store, within_days=-1)


def test_expiring_agreements_allocated_minutes(network_store: Store) -> None:
    from astrovault.agreements import expiring_agreements

    make_agreement(network_store, guaranteed_minutes_per_cycle=600)
    set_agreement_status(network_store, actor=ACTOR, code="agree-1", status="active")
    report = expiring_agreements(network_store, as_of="2027-10-01", within_days=120)
    assert report["expiring_count"] == 1
    row = report["agreements"][0]
    assert row["allocated_minutes_total"] == 600
    assert row["guaranteed_minutes_per_cycle"] == 600
    assert row["days_until_expiry"] == 91
    assert report["guaranteed_minutes_at_risk"] == 600
    assert report["horizon_on"] == "2028-01-29"


def test_milestone_summary_by_grant(grant_store: Store) -> None:
    from astrovault.milestones import milestone_summary

    make_milestone(grant_store, "ms-old", due_on="2027-03-31")
    make_milestone(grant_store, "ms-next", due_on="2027-09-30")
    summary = milestone_summary(grant_store, as_of="2027-07-01")
    assert summary["by_grant"] == [
        {
            "grant_code": "grant-1",
            "total": 2,
            "accepted": 0,
            "overdue": 1,
            "earliest_open_due_on": "2027-03-31",
        }
    ]
    scoped = milestone_summary(grant_store, grant_code="grant-1", as_of="2027-07-01")
    assert scoped["by_grant"][0]["overdue"] == 1
