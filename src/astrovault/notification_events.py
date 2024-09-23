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

from astrovault import validation as v
from astrovault.notifications import enqueue_in_transaction
from astrovault.store import Row, Store

_STAFF_FALLBACK_ROLES = ("safety-officer", "manager")


def _staff_fallback(store: Store) -> list[str]:
    rows = store.query(
        "SELECT email FROM staff_members WHERE status = 'active' "
        "AND staff_role IN ('safety-officer', 'manager') ORDER BY code"
    )
    return [str(row["email"]) for row in rows]


def _pi_email(store: Store, proposal: Row) -> str:
    pi = store.fetch("investigators", str(proposal["pi_code"]), "investigator")
    return str(pi["email"])


def notify_proposal_decided(store: Store, proposal: Row, decision: str) -> Row:
    return enqueue_in_transaction(
        store,
        kind="proposal-decided",
        recipient_email=_pi_email(store, proposal),
        dedupe_key=f"proposal-decided:{proposal['code']}:{decision}",
        values={
            "proposal_code": proposal["code"],
            "title": proposal["title"],
            "cycle_code": proposal["cycle_code"],
            "decision": decision,
        },
    )


def notify_allocation_awarded(
    store: Store,
    proposal: Row,
    *,
    allocation_id: int,
    telescope_code: str,
    allocated_minutes: int,
) -> Row:
    return enqueue_in_transaction(
        store,
        kind="allocation-awarded",
        recipient_email=_pi_email(store, proposal),
        dedupe_key=f"allocation-awarded:{allocation_id}",
        values={
            "allocation_id": allocation_id,
            "proposal_code": proposal["code"],
            "allocated_minutes": allocated_minutes,
            "telescope_code": telescope_code,
        },
    )


def notify_incident_critical(store: Store, incident: Row, *, event: str, detail: str) -> list[Row]:
    """Notify assigned staff, else safety-officers/managers, of a critical."""
    recipients: list[str] = []
    if incident["assigned_staff_code"]:
        staff = store.fetch("staff_members", str(incident["assigned_staff_code"]), "staff_member")
        recipients = [str(staff["email"])]
    else:
        recipients = _staff_fallback(store)
    scope = f"{incident['scope_type']} {incident['scope_code']}"
    return [
        enqueue_in_transaction(
            store,
            kind="incident-critical",
            recipient_email=email,
            dedupe_key=(f"incident-critical:{incident['code']}:{event}:{email.lower()}"),
            values={
                "incident_code": incident["code"],
                "title": incident["title"],
                "scope": scope,
                "detail": detail,
            },
        )
        for email in recipients
    ]


def notify_booking_confirmed(store: Store, booking: Row, program: Row) -> Row:
    return enqueue_in_transaction(
        store,
        kind="booking-confirmed",
        recipient_email=str(booking["visitor_email"]),
        dedupe_key=f"booking-confirmed:{booking['code']}",
        values={
            "booking_code": booking["code"],
            "visitor_name": booking["visitor_name"],
            "party_size": booking["party_size"],
            "program_code": program["code"],
            "starts_at": program["starts_at"],
        },
    )


def notify_invoice_issued(store: Store, invoice: Row) -> Row | None:
    """Enqueue to the institution contact; None when none is recorded."""
    institution = store.fetch("institutions", str(invoice["institution_code"]), "institution")
    contact = str(institution["contact_email"] or "")
    if not contact:
        return None
    return enqueue_in_transaction(
        store,
        kind="invoice-issued",
        recipient_email=contact,
        dedupe_key=f"invoice-issued:{invoice['code']}:{invoice['due_on']}",
        values={
            "invoice_code": invoice["code"],
            "institution_code": invoice["institution_code"],
            "issued_on": invoice["issued_on"],
            "due_on": invoice["due_on"],
            "total": v.format_money(int(invoice["total_cents"])),
        },
    )


def notify_maintenance_scheduled(store: Store, window: Row) -> list[Row]:
    recipients: list[str] = []
    if window["assigned_to"]:
        investigator = store.fetch("investigators", str(window["assigned_to"]), "investigator")
        recipients = [str(investigator["email"])]
    else:
        recipients = _staff_fallback(store)
    scope = f"{window['scope_type']} {window['scope_code']}"
    return [
        enqueue_in_transaction(
            store,
            kind="maintenance-scheduled",
            recipient_email=email,
            dedupe_key=f"maintenance-scheduled:{window['code']}:{email.lower()}",
            values={
                "window_code": window["code"],
                "kind": window["kind"],
                "scope": scope,
                "starts_at": window["starts_at"],
                "ends_at": window["ends_at"],
            },
        )
        for email in recipients
    ]


def scan_overdue_invoices(
    store: Store, *, actor: str, as_of: str | None = None
) -> dict[str, object]:
    """Enqueue invoice-overdue notices for issued, past-due, unpaid bills."""
    actor = v.require_actor(actor)
    day = v.parse_date(as_of, "as_of") if as_of else v.utc_now().date()
    enqueued: list[str] = []
    duplicates: list[str] = []
    skipped: list[str] = []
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
        for invoice in rows:
            contact = str(invoice["contact_email"] or "")
            if not contact:
                skipped.append(str(invoice["code"]))
                continue
            row = enqueue_in_transaction(
                store,
                kind="invoice-overdue",
                recipient_email=contact,
                dedupe_key=f"invoice-overdue:{invoice['code']}:{invoice['due_on']}",
                values={
                    "invoice_code": invoice["code"],
                    "institution_code": invoice["institution_code"],
                    "due_on": invoice["due_on"],
                    "outstanding": v.format_money(int(invoice["outstanding_cents"])),
                    "as_of": day.isoformat(),
                },
            )
            target = duplicates if row["duplicate"] else enqueued
            target.append(str(invoice["code"]))
        store.audit(
            actor,
            "notification.scan_overdue",
            "notification",
            "scan",
            {
                "as_of": day.isoformat(),
                "enqueued": enqueued,
                "duplicates": duplicates,
                "skipped_no_contact": skipped,
            },
        )
    return {
        "as_of": day.isoformat(),
        "enqueued": enqueued,
        "duplicates": duplicates,
        "skipped_no_contact": skipped,
        "enqueued_count": len(enqueued),
    }


def scan_run_reminders(
    store: Store,
    *,
    actor: str,
    as_of: str | None = None,
    within_hours: int = 24,
) -> dict[str, object]:
    """Enqueue run-reminder notices for scheduled runs starting soon."""
    actor = v.require_actor(actor)
    moment = v.parse_datetime(as_of, "as_of") if as_of else v.utc_now().replace(microsecond=0)
    within_hours = v.require_int(within_hours, "within_hours", minimum=1, maximum=24 * 30)
    horizon = moment + dt.timedelta(hours=within_hours)
    enqueued: list[str] = []
    duplicates: list[str] = []
    with store.transaction():
        rows = store.query(
            "SELECT r.*, i.email AS observer_email FROM observing_runs r "
            "JOIN investigators i ON i.code = r.observer_code "
            "WHERE r.status = 'scheduled' AND r.starts_at >= ? "
            "AND r.starts_at <= ? ORDER BY r.starts_at, r.code",
            (v.format_datetime(moment), v.format_datetime(horizon)),
        )
        for run in rows:
            row = enqueue_in_transaction(
                store,
                kind="run-reminder",
                recipient_email=str(run["observer_email"]),
                dedupe_key=f"run-reminder:{run['code']}:{run['starts_at']}",
                values={
                    "run_code": run["code"],
                    "telescope_code": run["telescope_code"],
                    "starts_at": run["starts_at"],
                    "ends_at": run["ends_at"],
                },
            )
            target = duplicates if row["duplicate"] else enqueued
            target.append(str(run["code"]))
        store.audit(
            actor,
            "notification.scan_run_reminders",
            "notification",
            "scan",
            {
                "as_of": v.format_datetime(moment),
                "within_hours": within_hours,
                "enqueued": enqueued,
                "duplicates": duplicates,
            },
        )
    return {
        "as_of": v.format_datetime(moment),
        "within_hours": within_hours,
        "enqueued": enqueued,
        "duplicates": duplicates,
        "enqueued_count": len(enqueued),
    }
