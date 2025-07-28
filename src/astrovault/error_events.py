"""Local error tracking: the ``error_events`` failure ledger.

The CLI records every typed error and unexpected exception it reports
(see ``cli.py``); this module is the domain side — recording, listing,
grouping, and retention pruning. Recording is deliberately separate
from the failure path: the CLI calls it best-effort after the original
error is already decided, so a recording failure can never mask or
replace the error the operator actually hit.

Messages are truncated to 500 characters at write time. That bounds
the ledger against a pathological exception message while keeping the
actionable head of every real one; the full text was already printed
to stderr (and a traceback is available with ``--debug``).
"""

from __future__ import annotations

from datetime import timedelta

from astrovault.errors import missing
from astrovault.registry_common import page_bounds
from astrovault.store import Row, Store
from astrovault.validation_dates import format_datetime, utc_now
from astrovault.validation_numbers import require_id, require_int
from astrovault.validation_text import optional_text, require_actor

MESSAGE_LIMIT = 500
MAX_RETENTION_DAYS = 36_500


def truncate_message(message: str) -> str:
    """The stored form of an error message: at most 500 characters."""
    if len(message) <= MESSAGE_LIMIT:
        return message
    return message[: MESSAGE_LIMIT - 1] + "…"


def record_error_event(
    store: Store,
    *,
    correlation_id: str,
    command: str,
    error_code: str,
    exit_code: int,
    message: str,
    actor: str | None,
) -> int:
    """Append one failure to the ledger and return its id."""
    cursor = store.conn.execute(
        "INSERT INTO error_events"
        "(occurred_at, correlation_id, command, error_code, exit_code, message, actor) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            format_datetime(utc_now()),
            correlation_id,
            command,
            error_code,
            exit_code,
            truncate_message(message),
            actor,
        ),
    )
    return int(cursor.lastrowid or 0)


def list_error_events(
    store: Store,
    *,
    limit: int = 100,
    offset: int = 0,
    error_code: str | None = None,
) -> tuple[list[Row], int]:
    """Newest failures first, optionally narrowed to one error code."""
    limit, offset = page_bounds(limit, offset)
    code = optional_text(error_code, "error_code", max_length=100) or None
    params = {"error_code": code, "limit": limit, "offset": offset}
    total_row = store.query_one(
        "SELECT COUNT(*) AS n FROM error_events "
        "WHERE (:error_code IS NULL OR error_code = :error_code)",
        params,
    )
    rows = store.query(
        "SELECT id, occurred_at, correlation_id, command, error_code, "
        "exit_code, message, actor FROM error_events "
        "WHERE (:error_code IS NULL OR error_code = :error_code) "
        "ORDER BY occurred_at DESC, id DESC LIMIT :limit OFFSET :offset",
        params,
    )
    return rows, int(total_row["n"]) if total_row else 0


def show_error_event(store: Store, *, id: int) -> Row:
    """One recorded failure by id, or a typed not-found."""
    row = store.query_one(
        "SELECT id, occurred_at, correlation_id, command, error_code, "
        "exit_code, message, actor FROM error_events WHERE id = ?",
        (require_id(id, "id"),),
    )
    if row is None:
        raise missing("error_event_not_found", f"error event not found: {id}")
    return row


def recent_error_count(store: Store, *, hours: int = 24) -> int:
    """Failures recorded in the last ``hours`` hours (health/metrics)."""
    since = format_datetime(utc_now() - timedelta(hours=hours))
    row = store.query_one("SELECT COUNT(*) AS n FROM error_events WHERE occurred_at >= ?", (since,))
    return int(row["n"]) if row else 0


def error_event_summary(store: Store) -> dict[str, object]:
    """Totals plus grouping by error code and by exit code."""
    totals = store.query_one(
        "SELECT COUNT(*) AS total, "
        "(SELECT COUNT(*) FROM error_events WHERE occurred_at >= ?) AS last_24h, "
        "MIN(occurred_at) AS first_occurred_at, "
        "MAX(occurred_at) AS last_occurred_at FROM error_events",
        (format_datetime(utc_now() - timedelta(hours=24)),),
    )
    by_code = store.query(
        "SELECT error_code, COUNT(*) AS events, MAX(occurred_at) AS last_occurred_at "
        "FROM error_events GROUP BY error_code ORDER BY events DESC, error_code"
    )
    by_exit_code = store.query(
        "SELECT exit_code, COUNT(*) AS events FROM error_events "
        "GROUP BY exit_code ORDER BY exit_code"
    )
    return {
        "total": int(totals["total"]) if totals else 0,
        "last_24h": int(totals["last_24h"]) if totals else 0,
        "first_occurred_at": totals["first_occurred_at"] if totals else None,
        "last_occurred_at": totals["last_occurred_at"] if totals else None,
        "by_code": by_code,
        "by_exit_code": by_exit_code,
    }


def prune_error_events(store: Store, *, actor: str, older_than_days: int) -> dict[str, object]:
    """Delete failures older than the retention horizon, audited.

    ``older_than_days=0`` prunes everything recorded before now. The
    delete and its audit row commit together, and the count deleted is
    reported so a cron-driven retention job can log what it removed.
    """
    actor = require_actor(actor)
    days = require_int(older_than_days, "older_than_days", minimum=0, maximum=MAX_RETENTION_DAYS)
    cutoff = format_datetime(utc_now() - timedelta(days=days))
    with store.transaction():
        cursor = store.conn.execute("DELETE FROM error_events WHERE occurred_at < ?", (cutoff,))
        deleted = int(cursor.rowcount)
        store.audit_action(
            actor,
            "error_event.prune",
            f"older-than-{days}d",
            deleted=deleted,
            cutoff=cutoff,
        )
    return {"deleted": deleted, "older_than_days": days, "cutoff": cutoff}
