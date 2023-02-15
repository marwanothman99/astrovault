"""Append-only schema migrations.

Each migration is a version number and the statements that move the schema
from the previous version to this one. Migrations are never edited after
release; new structure arrives as a new entry at the end. The store checks
contiguity and applies each migration atomically.
"""

from __future__ import annotations

Migration = tuple[int, tuple[str, ...]]

MIGRATIONS: tuple[Migration, ...] = (
    (
        1,
        (
            """
            CREATE TABLE sites (
                code TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                country TEXT NOT NULL DEFAULT '',
                latitude_deg REAL NOT NULL,
                longitude_deg REAL NOT NULL,
                elevation_m REAL NOT NULL,
                timezone TEXT NOT NULL DEFAULT 'UTC',
                status TEXT NOT NULL DEFAULT 'active',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE telescopes (
                code TEXT PRIMARY KEY,
                site_code TEXT NOT NULL REFERENCES sites(code),
                name TEXT NOT NULL,
                aperture_m REAL NOT NULL,
                focal_ratio REAL NOT NULL,
                mount_type TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'operational',
                commissioned_on TEXT,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX telescopes_site_idx ON telescopes(site_code)",
            """
            CREATE TABLE instruments (
                code TEXT PRIMARY KEY,
                telescope_code TEXT REFERENCES telescopes(code),
                name TEXT NOT NULL,
                kind TEXT NOT NULL,
                detector TEXT NOT NULL DEFAULT '',
                pixel_scale_arcsec REAL,
                status TEXT NOT NULL DEFAULT 'available',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX instruments_telescope_idx ON instruments(telescope_code)",
            """
            CREATE TABLE institutions (
                code TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                country TEXT NOT NULL DEFAULT '',
                contact_email TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            """
            CREATE TABLE investigators (
                code TEXT PRIMARY KEY,
                institution_code TEXT NOT NULL REFERENCES institutions(code),
                full_name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                role TEXT NOT NULL DEFAULT 'investigator',
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX investigators_institution_idx ON investigators(institution_code)",
            """
            CREATE TABLE audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                actor TEXT NOT NULL,
                action TEXT NOT NULL,
                entity TEXT NOT NULL,
                entity_id TEXT NOT NULL,
                detail TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX audit_entity_idx ON audit_log(entity, entity_id)",
            "CREATE INDEX audit_actor_idx ON audit_log(actor, created_at)",
        ),
    ),
)

LATEST_VERSION = MIGRATIONS[-1][0]
