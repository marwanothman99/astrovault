"""Domain events that enqueue notifications, and reminder scans.

Each ``notify_*`` helper runs inside the triggering mutation's
transaction (see ``notifications`` for the outbox contract): the
message commits or rolls back with the decision, award, incident,
booking, invoice, or maintenance window that caused it. Recipients
resolve from records that already carry an address — the PI for
proposal/allocation events, the visitor for bookings, the institution
contact for invoices, the assigned staff member (else active
safety-officers and managers) for critical incidents, and the assigned
investigator (else the same staff fallback) for maintenance. When no
address resolves, nothing is enqueued and the helper says so in its
return value; Astrovault never invents a recipient.

The scans are explicit operator commands, not a scheduler: overdue
invoices and upcoming runs enqueue once per dedupe key, so re-running
a scan is an idempotent no-op reported as duplicates.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence

from astrovault.notifications import enqueue_in_transaction
from astrovault.store import Row, Store
from astrovault.validation_dates import (
    format_datetime,
    parse_date,
    parse_datetime,
    utc_now,
)
from astrovault.validation_numbers import (
    format_money,
    require_int,
)
from astrovault.validation_text import require_actor

_STAFF_FALLBACK_ROLES = ("safety-officer", "manager")


def _send(
    store: Store, notification_kind: str, recipient: str, dedupe_key: str, **values: object
) -> Row:
    """Enqueue one rendered event message in the caller's transaction."""
    return enqueue_in_transaction(
        store,
        kind=notification_kind,
        recipient_email=recipient,
        dedupe_key=dedupe_key,
        values=values,
    )


def notification_detail(notification: Row | None) -> dict[str, object]:
    """Audit-detail fragment naming the enqueued notification, if any."""
    if notification is None:
        return {"notification_id": None, "notification_skipped_no_contact": True}
    return {"notification_id": notification["id"], "notification_status": notification["status"]}


def notification_ids(notifications: list[Row]) -> list[object]:
    """Ids of enqueued notifications, for result rows and audit detail."""
    return [row["id"] for row in notifications]


def _staff_fallback(store: Store) -> list[str]:
    rows = store.query(
        "SELECT email FROM staff_members WHERE status = 'active' "
        "AND staff_role IN ('safety-officer', 'manager') ORDER BY code"
    )
    return [str(row["email"]) for row in rows]


def _recipients(store: Store, table: str, label: str, assigned_code: object) -> list[str]:
    """The assigned person's email, else the safety staff fallback."""
    if assigned_code:
        person = store.fetch(table, str(assigned_code), label)
        return [str(person["email"])]
    return _staff_fallback(store)


def _send_many(
    store: Store, notification_kind: str, recipients: list[str], key_prefix: str, **values: object
) -> list[Row]:
    """Enqueue one event message per recipient, keyed per address."""
    return [
        _send(store, notification_kind, email, f"{key_prefix}:{email.lower()}", **values)
        for email in recipients
    ]


def _pi_email(store: Store, proposal: Row) -> str:
    pi = store.fetch("investigators", str(proposal["pi_code"]), "investigator")
    return str(pi["email"])


def notify_proposal_decided(store: Store, proposal: Row, decision: str) -> Row:
    return _send(
        store,
        "proposal-decided",
        _pi_email(store, proposal),
        f"proposal-decided:{proposal['code']}:{decision}",
        proposal_code=proposal["code"],
        title=proposal["title"],
        cycle_code=proposal["cycle_code"],
        decision=decision,
    )


def notify_allocation_awarded(
    store: Store, proposal: Row, *, allocation_id: int, telescope_code: str, allocated_minutes: int
) -> Row:
    return _send(
        store,
        "allocation-awarded",
        _pi_email(store, proposal),
        f"allocation-awarded:{allocation_id}",
        allocation_id=allocation_id,
        proposal_code=proposal["code"],
        allocated_minutes=allocated_minutes,
        telescope_code=telescope_code,
    )


def notify_incident_critical(store: Store, incident: Row, *, event: str, detail: str) -> list[Row]:
    """Notify assigned staff, else safety-officers/managers, of a critical."""
    recipients = _recipients(
        store, "staff_members", "staff_member", incident["assigned_staff_code"]
    )
    return _send_many(
        store,
        "incident-critical",
        recipients,
        f"incident-critical:{incident['code']}:{event}",
        incident_code=incident["code"],
        title=incident["title"],
        scope=f"{incident['scope_type']} {incident['scope_code']}",
        detail=detail,
    )


def notify_booking_confirmed(store: Store, booking: Row, program: Row) -> Row:
    return _send(
        store,
        "booking-confirmed",
        str(booking["visitor_email"]),
        f"booking-confirmed:{booking['code']}",
        booking_code=booking["code"],
        visitor_name=booking["visitor_name"],
        party_size=booking["party_size"],
        program_code=program["code"],
        starts_at=program["starts_at"],
    )


def notify_invoice_issued(store: Store, invoice: Row) -> Row | None:
    """Enqueue to the institution contact; None when none is recorded."""
    institution = store.fetch("institutions", str(invoice["institution_code"]), "institution")
    contact = str(institution["contact_email"] or "")
    if not contact:
        return None
    return _send(
        store,
        "invoice-issued",
        contact,
        f"invoice-issued:{invoice['code']}:{invoice['due_on']}",
        invoice_code=invoice["code"],
        institution_code=invoice["institution_code"],
        issued_on=invoice["issued_on"],
        due_on=invoice["due_on"],
        total=format_money(int(invoice["total_cents"])),
    )


def notify_maintenance_scheduled(store: Store, window: Row) -> list[Row]:
    recipients = _recipients(store, "investigators", "investigator", window["assigned_to"])
    return _send_many(
        store,
        "maintenance-scheduled",
        recipients,
        f"maintenance-scheduled:{window['code']}",
        window_code=window["code"],
        kind=window["kind"],
        scope=f"{window['scope_type']} {window['scope_code']}",
        starts_at=window["starts_at"],
        ends_at=window["ends_at"],
    )


def _scan(
    store: Store,
    *,
    actor: str,
    action: str,
    summary: dict[str, object],
    candidates: Sequence[tuple[str, Row | None]],
) -> dict[str, object]:
    """Classify scan candidates, audit the scan, and build its report.

    A candidate whose notification is None was skipped (no recipient
    address); duplicates are dedupe-key repeats from an earlier scan.
    Callers enqueue inside the scan transaction before calling this.
    """
    enqueued = [code for code, row in candidates if row is not None and not row["duplicate"]]
    duplicates = [code for code, row in candidates if row is not None and row["duplicate"]]
    skipped = [code for code, row in candidates if row is None]
    detail = {**summary, "enqueued": enqueued, "duplicates": duplicates}
    if skipped:
        detail["skipped_no_contact"] = skipped
    store.audit_action(actor, action, "scan", detail)
    return {**detail, "enqueued_count": len(enqueued)}


def scan_overdue_invoices(
    store: Store, *, actor: str, as_of: str | None = None
) -> dict[str, object]:
    """Enqueue invoice-overdue notices for issued, past-due, unpaid bills."""
    actor = require_actor(actor)
    day = parse_date(as_of, "as_of") if as_of else utc_now().date()
    with store.transaction():
        rows = store.query(
            "SELECT i.*, i.total_cents - COALESCE(p.paid_cents, 0) "
            "AS outstanding_cents, inst.contact_email FROM invoices i "
            "JOIN institutions inst ON inst.code = i.institution_code "
            "LEFT JOIN (SELECT invoice_code, SUM(amount_cents) AS paid_cents "
            "FROM invoice_payments GROUP BY invoice_code) p "
            "ON p.invoice_code = i.code "
            "WHERE i.status = 'issued' AND i.due_on < ? "
            "AND i.total_cents > COALESCE(p.paid_cents, 0) ORDER BY i.code",
            (day.isoformat(),),
        )
        candidates: list[tuple[str, Row | None]] = []
        for invoice in rows:
            contact = str(invoice["contact_email"] or "")
            candidates.append(
                (
                    str(invoice["code"]),
                    _send(
                        store,
                        "invoice-overdue",
                        contact,
                        f"invoice-overdue:{invoice['code']}:{invoice['due_on']}",
                        invoice_code=invoice["code"],
                        institution_code=invoice["institution_code"],
                        due_on=invoice["due_on"],
                        outstanding=format_money(int(invoice["outstanding_cents"])),
                        as_of=day.isoformat(),
                    )
                    if contact
                    else None,
                )
            )
        return _scan(
            store,
            actor=actor,
            action="notification.scan_overdue",
            summary={"as_of": day.isoformat()},
            candidates=candidates,
        )


def scan_run_reminders(
    store: Store, *, actor: str, as_of: str | None = None, within_hours: int = 24
) -> dict[str, object]:
    """Enqueue run-reminder notices for scheduled runs starting soon."""
    actor = require_actor(actor)
    moment = parse_datetime(as_of, "as_of") if as_of else utc_now().replace(microsecond=0)
    within_hours = require_int(within_hours, "within_hours", minimum=1, maximum=24 * 30)
    horizon = moment + dt.timedelta(hours=within_hours)
    with store.transaction():
        rows = store.query(
            "SELECT r.*, i.email AS observer_email FROM observing_runs r "
            "JOIN investigators i ON i.code = r.observer_code "
            "WHERE r.status = 'scheduled' AND r.starts_at >= ? "
            "AND r.starts_at <= ? ORDER BY r.starts_at, r.code",
            (format_datetime(moment), format_datetime(horizon)),
        )
        candidates = [
            (
                str(run["code"]),
                _send(
                    store,
                    "run-reminder",
                    str(run["observer_email"]),
                    f"run-reminder:{run['code']}:{run['starts_at']}",
                    run_code=run["code"],
                    telescope_code=run["telescope_code"],
                    starts_at=run["starts_at"],
                    ends_at=run["ends_at"],
                ),
            )
            for run in rows
        ]
        return _scan(
            store,
            actor=actor,
            action="notification.scan_run_reminders",
            summary={"as_of": format_datetime(moment), "within_hours": within_hours},
            candidates=candidates,
        )


def notify_run_interrupted(
    store: Store,
    run: Row,
    *,
    followup_code: str,
    event_code: str,
    interrupted_at: str,
    reason: str,
    actual_minutes: int,
) -> Row:
    """Notify the interrupted run's PI (via its allocation's proposal)."""
    row = store.query_one(
        "SELECT p.* FROM observing_runs r "
        "JOIN allocations a ON a.id = r.allocation_id "
        "JOIN proposals p ON p.code = a.proposal_code WHERE r.code = ?",
        (run["code"],),
    )
    assert row is not None  # noqa: S101 - run FK chain always resolves
    return _send(
        store,
        "run-interrupted",
        _pi_email(store, row),
        f"run-interrupted:{run['code']}:{followup_code}",
        run_code=run["code"],
        followup_code=followup_code,
        telescope_code=run["telescope_code"],
        interrupted_at=interrupted_at,
        event_code=event_code,
        reason=reason,
        actual_minutes=actual_minutes,
    )
