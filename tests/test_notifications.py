"""Notification outbox: dedupe, suppression, dispatch, failure, requeue."""

from pathlib import Path

import pytest

from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.notification_dispatch import (
    dispatch_notifications,
    list_suppressed,
    suppress_email,
    unsuppress_email,
)
from astrovault.notifications import (
    enqueue_in_transaction,
    enqueue_notification,
    get_notification,
    list_notifications,
    mark_notification_failed,
    requeue_notification,
)
from astrovault.store import Store
from tests.conftest import ACTOR, call_with, raises_code

VALUES = {
    "proposal_code": "prop-1",
    "title": "Transits",
    "cycle_code": "cycle-2027a",
    "decision": "accepted",
}


def enqueue(store: Store, **overrides: object) -> dict:
    defaults: dict[str, object] = {
        "kind": "proposal-decided",
        "recipient_email": "Pat@Example.org",
        "dedupe_key": "proposal-decided:prop-1:accepted",
        "values": VALUES,
    }
    return call_with(store, enqueue_notification, defaults, overrides)


def test_enqueue_renders_and_normalises(store: Store) -> None:
    row = enqueue(store)
    assert row["status"] == "pending" and row["duplicate"] is False
    assert row["recipient_email"] == "pat@example.org"
    assert row["subject"] == "Proposal prop-1 accepted"
    assert "Transits" in str(row["body"])
    assert row["attempts"] == 0 and row["sent_at"] is None
    assert get_notification(store, int(row["id"]))["dedupe_key"] == row["dedupe_key"]
    rows, total = list_notifications(store, status="pending", kind="proposal-decided")
    assert total == 1 and rows[0]["id"] == row["id"]
    rows, total = list_notifications(store, recipient_email="PAT@example.org")
    assert total == 1
    with raises_code(NotFoundError, "notification_not_found", 1):
        get_notification(store, 999)


def test_dedupe_is_idempotent_no_op(store: Store) -> None:
    first = enqueue(store)
    again = enqueue(store)
    assert again["id"] == first["id"] and again["duplicate"] is True
    # Even a different recipient under the same key is the same message.
    other = enqueue(store, recipient_email="other@example.org")
    assert other["duplicate"] is True
    assert other["recipient_email"] == "pat@example.org"
    _rows, total = list_notifications(store)
    assert total == 1


def test_enqueue_validation(store: Store) -> None:
    with raises_code(ValidationError, "invalid_email", 2):
        enqueue(store, recipient_email="not-an-email")
    with raises_code(ValidationError, "blank_field", 2):
        enqueue(store, dedupe_key="  ")
    with raises_code(ValidationError, "missing_template_value", 2):
        enqueue(store, values={"proposal_code": "prop-1"})
    with raises_code(ValidationError, "actor_required", 2):
        enqueue(store, actor="")


def test_suppression_lifecycle(store: Store) -> None:
    suppressed = suppress_email(store, actor=ACTOR, email="Pat@Example.org", reason="bounced")
    assert suppressed["duplicate"] is False
    assert suppress_email(store, actor=ACTOR, email="pat@example.org")["duplicate"]
    row = enqueue(store)
    assert row["status"] == "suppressed"
    rows, total = list_suppressed(store)
    assert total == 1 and rows[0]["reason"] == "bounced"
    # Requeue while still suppressed is a conflict.
    with raises_code(ConflictError, "recipient_suppressed", 1):
        requeue_notification(store, actor=ACTOR, notification_id=int(row["id"]))
    unsuppress_email(store, actor=ACTOR, email="pat@example.org")
    # Unsuppressing does not resurrect; explicit requeue does.
    assert get_notification(store, int(row["id"]))["status"] == "suppressed"
    requeued = requeue_notification(store, actor=ACTOR, notification_id=int(row["id"]))
    assert requeued["status"] == "pending"
    with raises_code(NotFoundError, "suppressed_email_not_found", 1):
        unsuppress_email(store, actor=ACTOR, email="pat@example.org")


def test_dispatch_dry_run_then_mark_sent(store: Store) -> None:
    enqueue(store)
    enqueue(
        store,
        dedupe_key="proposal-decided:prop-2:rejected",
        values={**VALUES, "proposal_code": "prop-2", "decision": "rejected"},
    )
    dry = dispatch_notifications(store, actor=ACTOR, dry_run=True)
    assert dry["dry_run"] is True and dry["count"] == 2
    assert "To: pat@example.org" in str(dry["rendered"])
    assert "X-Astrovault-Dedupe-Key: proposal-decided:prop-1:accepted" in str(dry["rendered"])
    rows, _total = list_notifications(store, status="pending")
    assert len(rows) == 2 and all(row["attempts"] == 0 for row in rows)
    sent = dispatch_notifications(store, actor=ACTOR, mark_sent=True, limit=1)
    assert sent["dry_run"] is False and sent["count"] == 1
    done = get_notification(store, int(sent["notification_ids"][0]))  # type: ignore[index]
    assert done["status"] == "sent" and done["attempts"] == 1 and done["sent_at"]
    rest = dispatch_notifications(store, actor=ACTOR, mark_sent=True)
    assert rest["count"] == 1
    empty = dispatch_notifications(store, actor=ACTOR, mark_sent=True)
    assert empty["count"] == 0 and empty["rendered"] == ""


def test_dispatch_to_handoff_file(store: Store, tmp_path: Path) -> None:
    enqueue(store)
    target = tmp_path / "handoff" / "mail.txt"
    result = dispatch_notifications(store, actor=ACTOR, output_path=str(target), mark_sent=True)
    assert result["rendered"] is None and result["output_path"] == str(target)
    text = target.read_text()
    assert "Subject: Proposal prop-1 accepted" in text
    assert oct(target.stat().st_mode)[-3:] == "600"
    with raises_code(ConflictError, "handoff_file_exists", 1):
        dispatch_notifications(store, actor=ACTOR, output_path=str(target))


def test_failure_and_requeue(store: Store) -> None:
    row = enqueue(store)
    failed = mark_notification_failed(
        store, actor=ACTOR, notification_id=int(row["id"]), reason="mailer down"
    )
    assert failed["status"] == "failed" and failed["attempts"] == 1
    assert failed["last_error"] == "mailer down"
    with raises_code(StateError, "already_in_state", 1):
        mark_notification_failed(store, actor=ACTOR, notification_id=int(row["id"]), reason="again")
    requeued = requeue_notification(store, actor=ACTOR, notification_id=int(row["id"]))
    assert requeued["status"] == "pending" and requeued["last_error"] == ""
    with raises_code(StateError, "already_in_state", 1):
        requeue_notification(store, actor=ACTOR, notification_id=int(row["id"]))
    dispatch_notifications(store, actor=ACTOR, mark_sent=True)
    with raises_code(StateError, "invalid_transition", 1):
        requeue_notification(store, actor=ACTOR, notification_id=int(row["id"]))
    with raises_code(ValidationError, "blank_field", 2):
        mark_notification_failed(store, actor=ACTOR, notification_id=int(row["id"]), reason="")


def test_enqueue_rolls_back_with_caller_transaction(store: Store) -> None:
    with pytest.raises(RuntimeError, match="boom"), store.transaction():
        enqueue_in_transaction(
            store,
            kind="proposal-decided",
            recipient_email="pat@example.org",
            dedupe_key="proposal-decided:prop-1:accepted",
            values=VALUES,
        )
        raise RuntimeError("boom")
    _rows, total = list_notifications(store)
    assert total == 0


def test_dispatch_handoff_unwritable(store: Store, tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from astrovault.errors import EnvironmentProblemError

    enqueue(store)
    blocker = tmp_path / "blocker"
    blocker.write_text("not a directory")
    with raises_code(EnvironmentProblemError, "handoff_unwritable", 2):
        dispatch_notifications(store, actor=ACTOR, output_path=str(blocker / "mail.txt"))

    def broken_open(*args: object, **kwargs: object) -> object:
        raise PermissionError("read-only directory")

    monkeypatch.setattr("astrovault.notification_dispatch.os.open", broken_open)
    with raises_code(EnvironmentProblemError, "handoff_unwritable", 2):
        dispatch_notifications(store, actor=ACTOR, output_path=str(tmp_path / "mail.txt"))
    monkeypatch.undo()

    def broken_fdopen(*args: object, **kwargs: object) -> object:
        raise OSError("disk full")

    monkeypatch.setattr("astrovault.notification_dispatch.os.fdopen", broken_fdopen)
    with raises_code(EnvironmentProblemError, "handoff_unwritable", 2):
        dispatch_notifications(store, actor=ACTOR, output_path=str(tmp_path / "mail.txt"))
