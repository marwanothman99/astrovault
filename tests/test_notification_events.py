"""Domain events enqueue notifications in the triggering transaction."""

import pytest

from astrovault.notifications import list_notifications
from astrovault.store import Store
from tests.conftest import ACTOR
from tests.test_reviews_allocations import accepted_proposal


def notifications(store: Store, kind: str) -> list[dict]:
    rows, _total = list_notifications(store, kind=kind)
    return rows


def test_proposal_decision_and_allocation_award_notify_pi(store: Store) -> None:
    from astrovault.allocations import award_allocation

    accepted_proposal(store)  # decides prop-1 accepted for pi-1
    decided = notifications(store, "proposal-decided")
    assert len(decided) == 1
    assert decided[0]["recipient_email"] == "pi-1@example.org"
    assert decided[0]["status"] == "pending"
    assert decided[0]["dedupe_key"] == "proposal-decided:prop-1:accepted"
    award_allocation(
        store,
        actor=ACTOR,
        proposal_code="prop-1",
        telescope_code="tel-1",
        allocated_hours="10",
    )
    awarded = notifications(store, "allocation-awarded")
    assert len(awarded) == 1
    assert "600 minutes" in str(awarded[0]["body"])


def test_failed_decision_leaves_no_notification(store: Store) -> None:
    from astrovault.errors import StateError
    from astrovault.proposals import decide_proposal
    from tests.test_proposals import seed_cycle, seed_people, seed_proposal

    seed_people(store)
    seed_cycle(store)
    seed_proposal(store)
    with pytest.raises(StateError):
        decide_proposal(store, actor=ACTOR, code="prop-1", decision="accepted")
    assert notifications(store, "proposal-decided") == []


def test_critical_incident_notifies_safety_staff_and_escalation(assets: Store) -> None:
    from astrovault.staff import create_staff_member
    from tests.test_incidents import escalate, report

    create_staff_member(
        assets,
        actor=ACTOR,
        code="safety-1",
        full_name="Sue Safety",
        email="safety@example.org",
        staff_role="safety-officer",
    )
    create_staff_member(
        assets,
        actor=ACTOR,
        code="ops-1",
        full_name="Ollie Ops",
        email="ops@example.org",
        staff_role="operator",
    )
    report(assets, severity="major")
    assert notifications(assets, "incident-critical") == []
    critical = report(assets, "inc-2", severity="critical", title="Dome fault")
    assert len(critical["notification_ids"]) == 1
    rows = notifications(assets, "incident-critical")
    assert [row["recipient_email"] for row in rows] == ["safety@example.org"]
    result = escalate(assets, code="inc-2")
    assert len(result["notification_ids"]) == 1
    rows = notifications(assets, "incident-critical")
    assert len(rows) == 2
    assert {row["dedupe_key"].split(":")[2] for row in rows} == {
        "created",
        "escalated",
    }


def test_assigned_critical_incident_notifies_assignee(assets: Store) -> None:
    from astrovault.staff import create_staff_member
    from tests.test_incidents import report

    create_staff_member(
        assets,
        actor=ACTOR,
        code="eng-1",
        full_name="Eve Engineer",
        email="eng@example.org",
        staff_role="engineer",
    )
    report(
        assets,
        severity="critical",
        title="Cooling fault",
        assigned_staff_code="eng-1",
    )
    rows = notifications(assets, "incident-critical")
    assert [row["recipient_email"] for row in rows] == ["eng@example.org"]


def test_booking_confirmation_and_waitlist_promotion(assets: Store) -> None:
    from astrovault.bookings import cancel_booking
    from tests.test_visitor_programs import book, open_program

    open_program(assets, capacity=2)
    book(assets, "bk-1", 2)
    book(assets, "bk-2", 1, waitlist=True)
    rows = notifications(assets, "booking-confirmed")
    assert [row["recipient_email"] for row in rows] == ["bk-1@example.org"]
    cancel_booking(assets, actor=ACTOR, code="bk-1")
    rows = notifications(assets, "booking-confirmed")
    assert {row["recipient_email"] for row in rows} == {
        "bk-1@example.org",
        "bk-2@example.org",
    }


def test_invoice_issue_and_overdue_scan(assets: Store) -> None:
    from astrovault.notification_events import scan_overdue_invoices
    from astrovault.people import create_institution
    from tests.test_invoices import issued_invoice

    issued_invoice(assets)  # astro-inst has no contact email in the seed
    assert notifications(assets, "invoice-issued") == []
    create_institution(
        assets,
        actor=ACTOR,
        code="billing-inst",
        name="Billing Institute",
        contact_email="billing@example.org",
    )
    issued_invoice(assets, "inv-2", institution_code="billing-inst")
    rows = notifications(assets, "invoice-issued")
    assert len(rows) == 1 and rows[0]["recipient_email"] == "billing@example.org"
    assert "USD 240.00" in str(rows[0]["body"])
    scan = scan_overdue_invoices(assets, actor=ACTOR, as_of="2027-06-15")
    assert scan["enqueued"] == ["inv-2"]
    assert scan["skipped_no_contact"] == ["inv-1"]
    again = scan_overdue_invoices(assets, actor=ACTOR, as_of="2027-06-16")
    assert again["enqueued"] == [] and again["duplicates"] == ["inv-2"]
    assert len(notifications(assets, "invoice-overdue")) == 1


def test_maintenance_scheduled_and_run_reminder_scan(store: Store) -> None:
    from astrovault.notification_events import scan_run_reminders
    from tests.test_maintenance import make_window
    from tests.test_runs import book, seed_network

    assets = store
    allocation_id = seed_network(store)
    window = make_window(assets, assigned_to="pi-1")
    assert len(window["notification_ids"]) == 1
    rows = notifications(assets, "maintenance-scheduled")
    assert rows[0]["recipient_email"] == "pi-1@example.org"
    book(assets, allocation_id)
    scan = scan_run_reminders(assets, actor=ACTOR, as_of="2027-03-01T00:00:00Z", within_hours=24)
    assert scan["enqueued"] == ["run-1"]
    again = scan_run_reminders(assets, actor=ACTOR, as_of="2027-03-01T01:00:00Z", within_hours=24)
    assert again["duplicates"] == ["run-1"]
    rows = notifications(assets, "run-reminder")
    assert rows[0]["recipient_email"] == "pi-1@example.org"


def test_escalating_non_critical_incident_sends_nothing(assets: Store) -> None:
    from tests.test_incidents import escalate, report

    report(assets, severity="major")
    result = escalate(assets)
    assert result["notification_ids"] == []
    assert notifications(assets, "incident-critical") == []


def test_incident_run_link_must_cover_scope(store: Store) -> None:
    from astrovault.errors import ConflictError
    from astrovault.instruments import create_instrument
    from astrovault.safety_common import AssetScope
    from tests.conftest import raises_code
    from tests.test_incidents import report
    from tests.test_runs import book, seed_network

    book(store, seed_network(store))
    create_instrument(store, actor=ACTOR, code="spec-1", name="Spec", kind="spectrograph")
    with raises_code(ConflictError, "incident_link_scope_mismatch", 1):
        report(
            store,
            scope=AssetScope("instrument", "spec-1"),
            run_code="run-1",
        )
