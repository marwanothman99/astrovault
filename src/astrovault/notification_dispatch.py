"""Suppression list and dispatch: handing the outbox to a mailer.

Dispatch renders pending notifications to stdout or an exclusive,
0600 handoff file and marks them sent only with ``mark_sent``; a plain
dispatch is a dry run and changes nothing. Delivery is at-least-once:
the rendered dedupe keys let the external mailer deduplicate a
redispatch. Suppressed addresses enqueue as ``suppressed`` (see
``notifications.enqueue_in_transaction``); unsuppressing never
resurrects old messages, requeue is explicit.
"""

from __future__ import annotations

import os
from pathlib import Path

from astrovault import registry_common as rc
from astrovault.errors import conflict, missing, unusable
from astrovault.notifications import normalize_email
from astrovault.registry_shapes import child_lister
from astrovault.store import Row, Store
from astrovault.validation_numbers import require_int
from astrovault.validation_text import (
    optional_text,
    require_actor,
)

MAX_DISPATCH = 500


def _suppression_row(store: Store, email: str) -> Row | None:
    return store.query_one("SELECT * FROM suppressed_emails WHERE email = ?", (email,))


def suppress_email(store: Store, *, actor: str, email: str, reason: str = "") -> Row:
    """Add an address to the suppression list (idempotent, reason kept)."""
    actor = require_actor(actor)
    email = normalize_email(email, "email")
    reason = optional_text(reason, "reason")
    with store.transaction():
        existing = _suppression_row(store, email)
        if existing is not None:
            existing["duplicate"] = True
            return existing
        rc.insert_row(store, "suppressed_emails", {"email": email, "reason": reason})
        store.audit(actor, "notification.suppress", "suppressed_email", email, reason=reason)
        row = _suppression_row(store, email)
        assert row is not None  # noqa: S101 - just inserted
        row["duplicate"] = False
        return row


def unsuppress_email(store: Store, *, actor: str, email: str) -> Row:
    """Remove an address from suppression; old messages stay suppressed."""
    actor = require_actor(actor)
    email = normalize_email(email, "email")
    with store.transaction():
        existing = _suppression_row(store, email)
        if existing is None:
            raise missing("suppressed_email_not_found", f"email is not suppressed: {email}")
        store.conn.execute("DELETE FROM suppressed_emails WHERE email = ?", (email,))
        store.audit(actor, "notification.unsuppress", "suppressed_email", email)
        existing["duplicate"] = False
        return existing


list_suppressed = child_lister("suppressed_emails", "email", ())


def _render_block(row: Row) -> str:
    return (
        f"To: {row['recipient_email']}\n"
        f"Subject: {row['subject']}\n"
        f"X-Astrovault-Notification: {row['id']}\n"
        f"X-Astrovault-Kind: {row['kind']}\n"
        f"X-Astrovault-Dedupe-Key: {row['dedupe_key']}\n"
        f"\n{row['body']}\n"
    )


def _write_handoff(path: Path, text: str) -> None:
    """Write the handoff file exclusively at 0600; never overwrite."""
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise unusable("handoff_unwritable", f"cannot write handoff file {path}: {exc}") from exc
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError as exc:
        raise conflict("handoff_file_exists", f"handoff file already exists: {path}") from exc
    except OSError as exc:
        raise unusable("handoff_unwritable", f"cannot write handoff file {path}: {exc}") from exc
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
    except OSError as exc:
        raise unusable("handoff_unwritable", f"cannot write handoff file {path}: {exc}") from exc


def dispatch_notifications(
    store: Store,
    *,
    actor: str,
    dry_run: bool = False,
    mark_sent: bool = False,
    output_path: str | None = None,
    limit: int = MAX_DISPATCH,
) -> dict[str, object]:
    """Render pending notifications for the external mailer.

    Without ``mark_sent`` this is a dry run (``dry_run`` is accepted for
    explicitness and reported back): nothing is marked, attempts do not
    move. With ``mark_sent`` the rendered rows become ``sent`` in the
    same transaction that selected them, each attempt counted.
    """
    actor = require_actor(actor)
    limit = require_int(limit, "limit", minimum=1, maximum=MAX_DISPATCH)
    with store.transaction():
        rows = store.query(
            "SELECT * FROM notifications WHERE status = 'pending' " "ORDER BY id LIMIT ?", (limit,)
        )
        rendered = "\n---\n".join(_render_block(row) for row in rows)
        if output_path:
            _write_handoff(Path(output_path), rendered + ("\n" if rendered else ""))
        if mark_sent and rows:
            now = rc.now_text()
            store.conn.execute(
                "UPDATE notifications SET status = 'sent', sent_at = ?, "
                "attempts = attempts + 1, updated_at = ? WHERE id IN "
                "(SELECT id FROM notifications WHERE status = 'pending' "
                "ORDER BY id LIMIT ?)",
                (now, now, limit),
            )
            store.audit_action(
                actor,
                "notification.dispatch",
                "dispatch",
                count=len(rows),
                ids=[int(row["id"]) for row in rows],
                output_path=output_path or "",
            )
    return {
        "dry_run": not mark_sent,
        "requested_dry_run": dry_run,
        "mark_sent": mark_sent,
        "count": len(rows),
        "notification_ids": [int(row["id"]) for row in rows],
        "output_path": output_path,
        "rendered": None if output_path else rendered,
    }
