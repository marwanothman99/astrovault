"""Migration data, version 21: Virtual Observatory data access.

``saved_queries`` stores named ADQL statements against the VO
catalogue: the text is validated against the declared catalogue at
save time, the owner actor is recorded, and sharing is a visibility
flag (public queries are visible to every actor, private ones only
to their owner). Run bookkeeping (``run_count``, ``last_run_at``)
moves only through ``vo run-saved``, audited like every mutation.
The catalogue tables themselves are declared specs over existing
tables (see ``vocab_vo``), so no other structure is needed.
Append-only: released migrations are never edited. See ``schema.py``.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

VO_MIGRATIONS: tuple[Migration, ...] = (
    (
        21,
        (
            "CREATE TABLE saved_queries ("
            "code TEXT PRIMARY KEY, "
            "name TEXT NOT NULL, "
            "adql TEXT NOT NULL, "
            "owner_actor TEXT NOT NULL, "
            "visibility TEXT NOT NULL CHECK (visibility IN ('public', 'private')), "
            "run_count INTEGER NOT NULL DEFAULT 0 CHECK (run_count >= 0), "
            "last_run_at TEXT, "
            "notes TEXT NOT NULL DEFAULT '', "
            "created_at TEXT NOT NULL, "
            "updated_at TEXT NOT NULL)",
            "CREATE INDEX saved_queries_owner_idx "
            "ON saved_queries(owner_actor, visibility, code)",
            "CREATE INDEX saved_queries_visibility_idx " "ON saved_queries(visibility, code)",
        ),
    ),
)
