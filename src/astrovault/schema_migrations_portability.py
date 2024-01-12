"""Migration data, version 7: actors for strict-actor permissions.

Append-only: released migrations are never edited; new structure arrives
as a new entry here or in the next era module. See ``schema.py``.

An actor is a named identity with a closed role vocabulary and an
active/disabled lifecycle. ``name`` is unique as well as ``code`` so the
audit trail cannot carry two actors who present identically. Import/export
and backup/restore need no tables of their own: bundles and backup files
live outside the database, and their audit entries use the existing log.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

PORTABILITY_MIGRATIONS: tuple[Migration, ...] = (
    (
        7,
        (
            """
            CREATE TABLE actors (
                code TEXT PRIMARY KEY,
                name TEXT NOT NULL UNIQUE,
                role TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (role IN ('admin', 'operator', 'observer',
                                'billing', 'safety-officer')),
                CHECK (status IN ('active', 'disabled'))
            )
            """,
            "CREATE INDEX actors_role_idx ON actors(role, status)",
        ),
    ),
)
