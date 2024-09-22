"""Notification outbox: rendered messages awaiting an external mailer.

Astrovault never sends mail itself — there is no SMTP client and no mail
secret anywhere in the system. Domain events enqueue a rendered
notification in the same transaction as the triggering mutation, so a
rolled-back decision leaves no message behind and a committed one
cannot lose its message. ``dispatch`` renders pending messages to
stdout or a handoff file for an external mailer and marks them sent
only when explicitly told to (``mark_sent``); a plain dispatch is a
dry run and changes nothing. Delivery is therefore at-least-once: if
the mailer dies after reading the handoff, the same dedupe keys are
rendered again and the mailer can deduplicate on them.

Enqueue is idempotent on ``dedupe_key``: a repeat returns the existing
row flagged ``duplicate`` and writes nothing. An address on the
suppression list enqueues as ``suppressed`` instead of ``pending``;
unsuppressing does not resurrect old messages (requeue is explicit).
Addresses are normalised to lowercase for storage and suppression.
"""

from __future__ import annotations

from collections.abc import Mapping

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import (
    NOTIFICATION_KINDS,
    NOTIFICATION_STATUSES,
    NOTIFICATION_TRANSITIONS,
)
from astrovault.errors import ConflictError
from astrovault.notification_templates import render_notification
from astrovault.store import Row, Store


def normalize_email(value: str | None, field: str = "recipient_email") -> str:
    """A validated email address, lowercased for storage and matching."""
    return v.require_email(value, field).lower()


def _fetch(store: Store, notification_id: int) -> Row:
    return rc.fetch_by_id(store, "notifications", notification_id, "notification")


def enqueue_in_transaction(
    store: Store,
    *,
    kind: str,
    recipient_email: str,
    dedupe_key: str,
    values: Mapping[str, object],
) -> Row:
    """Enqueue inside the caller's transaction (the domain-event path).

    The caller owns the transaction and the audit entry for the
    triggering mutation; this only renders and inserts, or reports the
    existing row when the dedupe key was already enqueued.
    """
    kind = v.require_choice(kind, NOTIFICATION_KINDS, "kind")
    recipient = normalize_email(recipient_email)
    dedupe_key = v.require_text(dedupe_key, "dedupe_key", max_length=200)
    existing = store.query_one("SELECT * FROM notifications WHERE dedupe_key = ?", (dedupe_key,))
    if existing is not None:
        existing["duplicate"] = True
        return existing
    subject, body = render_notification(kind, values)
    suppressed = store.query_one(
        "SELECT email FROM suppressed_emails WHERE email = ?", (recipient,)
    )
    notification_id = rc.insert_row(
        store,
        "notifications",
        {
            "kind": kind,
            "recipient_email": recipient,
            "subject": subject,
            "body": body,
            "status": "suppressed" if suppressed else "pending",
            "dedupe_key": dedupe_key,
        },
    )
    row = _fetch(store, notification_id)
    row["duplicate"] = False
    return row


def enqueue_notification(
    store: Store,
    *,
    actor: str,
    kind: str,
    recipient_email: str,
    dedupe_key: str,
    values: Mapping[str, object],
) -> Row:
    """Manually enqueue one notification (audited; duplicates are no-ops)."""
    actor = v.require_actor(actor)
    with store.transaction():
        row = enqueue_in_transaction(
            store,
            kind=kind,
            recipient_email=recipient_email,
            dedupe_key=dedupe_key,
            values=values,
        )
        if not row["duplicate"]:
            store.audit(
                actor,
                "notification.enqueue",
                "notification",
                str(row["id"]),
                {
                    "kind": row["kind"],
                    "recipient": row["recipient_email"],
                    "status": row["status"],
                    "dedupe_key": row["dedupe_key"],
                },
            )
        return row


def get_notification(store: Store, notification_id: int) -> Row:
    notification_id = v.require_int(notification_id, "notification_id", minimum=1, maximum=10**12)
    return _fetch(store, notification_id)


def list_notifications(
    store: Store,
    *,
    status: str | None = None,
    kind: str | None = None,
    recipient_email: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    return rc.paged_table(
        store,
        "notifications",
        where=(
            "WHERE (:status IS NULL OR status = :status) "
            "AND (:kind IS NULL OR kind = :kind) "
            "AND (:recipient IS NULL OR recipient_email = :recipient)"
        ),
        params={
            "status": v.optional_choice(status, NOTIFICATION_STATUSES, "status"),
            "kind": v.optional_choice(kind, NOTIFICATION_KINDS, "kind"),
            "recipient": (normalize_email(recipient_email) if recipient_email else None),
        },
        order_by="id",
        limit=limit,
        offset=offset,
    )


def mark_notification_failed(store: Store, *, actor: str, notification_id: int, reason: str) -> Row:
    """Record the external mailer's failure report for one message."""
    actor = v.require_actor(actor)
    notification_id = v.require_int(notification_id, "notification_id", minimum=1, maximum=10**12)
    reason = v.require_text(reason, "reason")
    with store.transaction():
        row = _fetch(store, notification_id)
        rc.check_transition(str(row["status"]), "failed", NOTIFICATION_TRANSITIONS, "notification")
        store.conn.execute(
            "UPDATE notifications SET status = 'failed', attempts = attempts + 1, "
            "last_error = ?, updated_at = ? WHERE id = ?",
            (reason, rc.now_text(), notification_id),
        )
        store.audit(
            actor,
            "notification.failed",
            "notification",
            str(notification_id),
            {"reason": reason},
        )
        return _fetch(store, notification_id)


def requeue_notification(store: Store, *, actor: str, notification_id: int) -> Row:
    """Return a failed or suppressed message to pending for redispatch."""
    actor = v.require_actor(actor)
    notification_id = v.require_int(notification_id, "notification_id", minimum=1, maximum=10**12)
    with store.transaction():
        row = _fetch(store, notification_id)
        rc.check_transition(str(row["status"]), "pending", NOTIFICATION_TRANSITIONS, "notification")
        suppressed = store.query_one(
            "SELECT email FROM suppressed_emails WHERE email = ?",
            (row["recipient_email"],),
        )
        if suppressed is not None:
            raise ConflictError(
                f"recipient {row['recipient_email']} is still suppressed",
                code="recipient_suppressed",
            )
        store.conn.execute(
            "UPDATE notifications SET status = 'pending', sent_at = NULL, "
            "last_error = '', updated_at = ? WHERE id = ?",
            (rc.now_text(), notification_id),
        )
        store.audit(
            actor,
            "notification.requeue",
            "notification",
            str(notification_id),
            {"from": row["status"]},
        )
        return _fetch(store, notification_id)
