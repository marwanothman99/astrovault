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
    (
        2,
        (
            """
            CREATE TABLE observing_cycles (
                code TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                starts_on TEXT NOT NULL,
                ends_on TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft',
                min_reviews INTEGER NOT NULL DEFAULT 2,
                max_requested_hours REAL NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (ends_on >= starts_on),
                CHECK (min_reviews >= 1),
                CHECK (max_requested_hours > 0)
            )
            """,
            """
            CREATE TABLE proposals (
                code TEXT PRIMARY KEY,
                cycle_code TEXT NOT NULL REFERENCES observing_cycles(code),
                pi_code TEXT NOT NULL REFERENCES investigators(code),
                title TEXT NOT NULL,
                abstract TEXT NOT NULL DEFAULT '',
                science_category TEXT NOT NULL,
                requested_hours REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft',
                submitted_at TEXT,
                decided_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (requested_hours > 0)
            )
            """,
            "CREATE INDEX proposals_cycle_idx ON proposals(cycle_code, status)",
            "CREATE INDEX proposals_pi_idx ON proposals(pi_code)",
            """
            CREATE TABLE proposal_co_investigators (
                proposal_code TEXT NOT NULL REFERENCES proposals(code),
                investigator_code TEXT NOT NULL REFERENCES investigators(code),
                created_at TEXT NOT NULL,
                PRIMARY KEY (proposal_code, investigator_code)
            )
            """,
            "CREATE INDEX co_investigators_person_idx "
            "ON proposal_co_investigators(investigator_code)",
            """
            CREATE TABLE reviews (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                proposal_code TEXT NOT NULL REFERENCES proposals(code),
                reviewer_code TEXT NOT NULL REFERENCES investigators(code),
                score REAL NOT NULL,
                recommendation TEXT NOT NULL,
                comment TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                UNIQUE (proposal_code, reviewer_code),
                CHECK (score >= 0 AND score <= 10)
            )
            """,
            "CREATE INDEX reviews_proposal_idx ON reviews(proposal_code)",
            """
            CREATE TABLE allocations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                proposal_code TEXT NOT NULL REFERENCES proposals(code),
                telescope_code TEXT NOT NULL REFERENCES telescopes(code),
                allocated_hours REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'awarded',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (allocated_hours > 0)
            )
            """,
            "CREATE INDEX allocations_proposal_idx ON allocations(proposal_code, status)",
            "CREATE INDEX allocations_telescope_idx ON allocations(telescope_code, status)",
        ),
    ),
)

LATEST_VERSION = MIGRATIONS[-1][0]

# Tables keyed by a stable ``code`` primary key. This is the one allowlist
# the store and list queries consult before interpolating a table name.
CODE_TABLES = frozenset(
    {
        "sites",
        "telescopes",
        "instruments",
        "institutions",
        "investigators",
        "observing_cycles",
        "proposals",
    }
)
