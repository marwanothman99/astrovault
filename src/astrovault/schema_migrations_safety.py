"""Migration data, version 5: maintenance, interlocks, incidents, conditions.

Append-only: released migrations are never edited; new structure arrives
as a new entry here or in the next era module. See ``schema.py``.

Asset scope is polymorphic (``scope_type`` in site/telescope/instrument
plus ``scope_code``), so no foreign key can express it; the domain layer
validates the code against the matching registry table inside the write
transaction. Environmental quantities are exact integers: temperature,
wind speed, and pressure in tenths, seeing in thousandths.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

SAFETY_MIGRATIONS: tuple[Migration, ...] = (
    (
        5,
        (
            """
            CREATE TABLE maintenance_windows (
                code TEXT PRIMARY KEY,
                scope_type TEXT NOT NULL,
                scope_code TEXT NOT NULL,
                kind TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'planned',
                starts_at TEXT NOT NULL,
                ends_at TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                assigned_to TEXT REFERENCES investigators(code),
                blocks_scheduling INTEGER NOT NULL DEFAULT 1,
                completed_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (scope_type IN ('site', 'telescope', 'instrument')),
                CHECK (ends_at > starts_at),
                CHECK (blocks_scheduling IN (0, 1))
            )
            """,
            "CREATE INDEX maintenance_scope_idx "
            "ON maintenance_windows(scope_type, scope_code, status, starts_at)",
            "CREATE INDEX maintenance_status_idx "
            "ON maintenance_windows(status, starts_at, ends_at)",
            """
            CREATE TABLE safety_interlocks (
                code TEXT PRIMARY KEY,
                scope_type TEXT NOT NULL,
                scope_code TEXT NOT NULL,
                interlock_type TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'engaged',
                reason TEXT NOT NULL,
                engaged_by TEXT NOT NULL,
                engaged_at TEXT NOT NULL,
                released_by TEXT,
                released_at TEXT,
                release_reason TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (scope_type IN ('site', 'telescope', 'instrument')),
                CHECK (status IN ('engaged', 'released')),
                CHECK (status != 'released' OR released_at IS NOT NULL)
            )
            """,
            "CREATE INDEX interlocks_scope_idx "
            "ON safety_interlocks(scope_type, scope_code, status)",
            """
            CREATE TABLE incidents (
                code TEXT PRIMARY KEY,
                scope_type TEXT NOT NULL,
                scope_code TEXT NOT NULL,
                severity TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                reported_by TEXT NOT NULL,
                occurred_at TEXT NOT NULL,
                resolved_at TEXT,
                resolution TEXT NOT NULL DEFAULT '',
                maintenance_window_code TEXT REFERENCES maintenance_windows(code),
                run_code TEXT REFERENCES observing_runs(code),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (scope_type IN ('site', 'telescope', 'instrument'))
            )
            """,
            "CREATE INDEX incidents_scope_idx ON incidents(scope_type, scope_code, status)",
            "CREATE INDEX incidents_status_idx ON incidents(status, severity, occurred_at)",
            "CREATE INDEX incidents_run_idx ON incidents(run_code)",
            """
            CREATE TABLE environmental_readings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                site_code TEXT NOT NULL REFERENCES sites(code),
                recorded_at TEXT NOT NULL,
                temperature_tenths INTEGER NOT NULL,
                humidity_percent INTEGER NOT NULL,
                wind_speed_tenths INTEGER NOT NULL,
                wind_direction_deg INTEGER NOT NULL,
                pressure_tenths INTEGER NOT NULL,
                seeing_milli_arcsec INTEGER,
                cloud_cover_percent INTEGER,
                created_at TEXT NOT NULL,
                UNIQUE (site_code, recorded_at),
                CHECK (humidity_percent BETWEEN 0 AND 100),
                CHECK (wind_speed_tenths >= 0),
                CHECK (wind_direction_deg BETWEEN 0 AND 359),
                CHECK (seeing_milli_arcsec IS NULL OR seeing_milli_arcsec > 0),
                CHECK (cloud_cover_percent IS NULL
                       OR cloud_cover_percent BETWEEN 0 AND 100)
            )
            """,
            "CREATE INDEX readings_site_time_idx "
            "ON environmental_readings(site_code, recorded_at DESC)",
            """
            CREATE TABLE site_conditions (
                site_code TEXT PRIMARY KEY REFERENCES sites(code),
                max_wind_tenths INTEGER NOT NULL,
                max_humidity_percent INTEGER NOT NULL,
                min_temperature_tenths INTEGER NOT NULL,
                max_temperature_tenths INTEGER NOT NULL,
                max_reading_age_minutes INTEGER NOT NULL DEFAULT 180,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (max_wind_tenths > 0),
                CHECK (max_humidity_percent BETWEEN 1 AND 100),
                CHECK (min_temperature_tenths < max_temperature_tenths),
                CHECK (max_reading_age_minutes > 0)
            )
            """,
            """
            CREATE TABLE asset_maintenance_config (
                scope_type TEXT NOT NULL,
                scope_code TEXT NOT NULL,
                interval_days INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (scope_type, scope_code),
                CHECK (scope_type IN ('site', 'telescope', 'instrument')),
                CHECK (interval_days > 0)
            )
            """,
        ),
    ),
)
