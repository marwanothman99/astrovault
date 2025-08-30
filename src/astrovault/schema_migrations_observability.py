"""Migration data, version 20: local error tracking.

``error_events`` is the CLI's own failure ledger: one row per typed
error or unexpected exception a command reports, stamped with the
invocation's correlation id so it joins to the log stream. The message
is truncated at write time (500 characters) and the actor is nullable
because a failure can precede actor resolution. Indexes serve the two
read shapes: newest-first listing and grouping by error code.
Append-only: released migrations are never edited. See ``schema.py``.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

OBSERVABILITY_MIGRATIONS: tuple[Migration, ...] = (
    (
        20,
        (
            "CREATE TABLE error_events ("
            "id INTEGER PRIMARY KEY, "
            "occurred_at TEXT NOT NULL, "
            "correlation_id TEXT NOT NULL, "
            "command TEXT NOT NULL, "
            "error_code TEXT NOT NULL, "
            "exit_code INTEGER NOT NULL CHECK (exit_code IN (1, 2)), "
            "message TEXT NOT NULL, "
            "actor TEXT)",
            "CREATE INDEX error_events_occurred_idx " "ON error_events(occurred_at DESC, id DESC)",
            "CREATE INDEX error_events_code_idx " "ON error_events(error_code, occurred_at DESC)",
        ),
    ),
)
