"""Migration data, version 24: photometry and light curves.

``photometry_points`` is the measured series: one magnitude per
target, instant, filter, and instrument, with its uncertainty,
quality flag, optional exposure provenance, and optional airmass
(the extinction fit's x-axis). The unique key makes a re-ingested
file a row conflict rather than a silently doubled light curve.
``comp_stars`` declares, per target and filter, the comparison
stars differential photometry calibrates against, with the known
magnitude the offset is measured from. ``standard_stars`` and
``standard_star_magnitudes`` are the catalogue zero-points and
extinction fits anchor to: one code-keyed standard per target,
one catalogue magnitude per filter. ``eclipse_events`` records
timed minima for O-C work, primary and secondary kept apart.

Foreign keys point at the existing registry -- targets,
instruments, exposures -- so photometry never duplicates a name
the registry owns. Vocabulary columns carry CHECK constraints
mirroring ``vocab_photometry``. Append-only: released migrations
are never edited. See ``schema.py``.

Upgrade behaviour: no backfill. No magnitude, comparison star, or
standard can be inferred from existing rows honestly, and an
empty photometry section on an upgraded database is the truthful
state; operators record points and declare standards explicitly,
each act audited.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

PHOTOMETRY_MIGRATIONS: tuple[Migration, ...] = (
    (
        24,
        (
            """
            CREATE TABLE photometry_points (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                target_code TEXT NOT NULL REFERENCES targets(code),
                observed_at TEXT NOT NULL,
                filter_name TEXT NOT NULL,
                magnitude_milli INTEGER NOT NULL,
                uncertainty_milli INTEGER NOT NULL,
                instrument_code TEXT NOT NULL REFERENCES instruments(code),
                exposure_id INTEGER REFERENCES exposures(id),
                quality TEXT NOT NULL DEFAULT 'good',
                airmass_milli INTEGER,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (filter_name IN
                    ('U', 'B', 'V', 'R', 'I', 'g', 'r', 'i', 'z', 'clear')),
                CHECK (quality IN ('good', 'suspect', 'rejected')),
                CHECK (uncertainty_milli > 0),
                CHECK (airmass_milli IS NULL OR airmass_milli >= 1000),
                UNIQUE (target_code, observed_at, filter_name, instrument_code)
            )
            """,
            "CREATE INDEX photometry_points_target_idx "
            "ON photometry_points(target_code, filter_name, observed_at, id)",
            "CREATE INDEX photometry_points_night_idx "
            "ON photometry_points(instrument_code, filter_name, observed_at, id)",
            """
            CREATE TABLE comp_stars (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                target_code TEXT NOT NULL REFERENCES targets(code),
                comp_target_code TEXT NOT NULL REFERENCES targets(code),
                filter_name TEXT NOT NULL,
                known_magnitude_milli INTEGER NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (filter_name IN
                    ('U', 'B', 'V', 'R', 'I', 'g', 'r', 'i', 'z', 'clear')),
                CHECK (target_code != comp_target_code),
                UNIQUE (target_code, comp_target_code, filter_name)
            )
            """,
            "CREATE INDEX comp_stars_target_idx " "ON comp_stars(target_code, filter_name, id)",
            """
            CREATE TABLE standard_stars (
                code TEXT PRIMARY KEY,
                target_code TEXT NOT NULL REFERENCES targets(code),
                status TEXT NOT NULL DEFAULT 'candidate',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (status IN ('candidate', 'active', 'retired'))
            )
            """,
            "CREATE INDEX standard_stars_target_idx "
            "ON standard_stars(target_code, status, code)",
            """
            CREATE TABLE standard_star_magnitudes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                standard_code TEXT NOT NULL REFERENCES standard_stars(code),
                filter_name TEXT NOT NULL,
                magnitude_milli INTEGER NOT NULL,
                uncertainty_milli INTEGER,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (filter_name IN
                    ('U', 'B', 'V', 'R', 'I', 'g', 'r', 'i', 'z', 'clear')),
                CHECK (uncertainty_milli IS NULL OR uncertainty_milli > 0),
                UNIQUE (standard_code, filter_name)
            )
            """,
            "CREATE INDEX standard_star_magnitudes_standard_idx "
            "ON standard_star_magnitudes(standard_code, filter_name, id)",
            """
            CREATE TABLE eclipse_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                target_code TEXT NOT NULL REFERENCES targets(code),
                observed_at TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'primary',
                uncertainty_seconds INTEGER,
                depth_milli INTEGER,
                instrument_code TEXT REFERENCES instruments(code),
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (kind IN ('primary', 'secondary')),
                CHECK (uncertainty_seconds IS NULL OR uncertainty_seconds > 0),
                CHECK (depth_milli IS NULL OR depth_milli > 0),
                UNIQUE (target_code, observed_at, kind)
            )
            """,
            "CREATE INDEX eclipse_events_target_idx "
            "ON eclipse_events(target_code, kind, observed_at, id)",
        ),
    ),
)
