"""Migration data, versions 3-4: exact minutes, runs, calibration, archive.

Append-only: released migrations are never edited; new structure arrives
as a new entry in the newest data module. See ``schema.py`` for assembly.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

OPERATIONS_MIGRATIONS: tuple[Migration, ...] = (
    (
        3,
        (
            # Exact time: float hours become integer minutes. The three
            # tables carrying hours are rebuilt (SQLite cannot retype a
            # column in place); legacy values backfill with
            # CAST(hours * 60 + 0.5 AS INTEGER), i.e. round-half-up on the
            # stored positive float, the closest whole minute to what was
            # recorded. The store disables foreign keys around each
            # migration and verifies foreign_key_check before committing,
            # which is the documented SQLite table-rebuild procedure.
            "CREATE TABLE observing_cycles_new (code TEXT PRIMARY KEY, "
            "name TEXT NOT NULL, starts_on TEXT NOT NULL, ends_on TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'draft', "
            "min_reviews INTEGER NOT NULL DEFAULT 2, "
            "max_requested_minutes INTEGER NOT NULL, created_at TEXT NOT NULL, "
            "updated_at TEXT NOT NULL, CHECK (ends_on >= starts_on), "
            "CHECK (min_reviews >= 1), CHECK (max_requested_minutes > 0))",
            "INSERT INTO observing_cycles_new(code, name, starts_on, ends_on, status, "
            "min_reviews, max_requested_minutes, created_at, updated_at) "
            "SELECT code, name, starts_on, ends_on, status, min_reviews, "
            "CAST(max_requested_hours * 60 + 0.5 AS INTEGER), created_at, updated_at "
            "FROM observing_cycles",
            "DROP TABLE observing_cycles",
            "ALTER TABLE observing_cycles_new RENAME TO observing_cycles",
            "CREATE TABLE proposals_new (code TEXT PRIMARY KEY, "
            "cycle_code TEXT NOT NULL REFERENCES observing_cycles(code), "
            "pi_code TEXT NOT NULL REFERENCES investigators(code), "
            "title TEXT NOT NULL, abstract TEXT NOT NULL DEFAULT '', "
            "science_category TEXT NOT NULL, requested_minutes INTEGER NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'draft', submitted_at TEXT, "
            "decided_at TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL, "
            "CHECK (requested_minutes > 0))",
            "INSERT INTO proposals_new(code, cycle_code, pi_code, title, abstract, "
            "science_category, requested_minutes, status, submitted_at, decided_at, "
            "created_at, updated_at) "
            "SELECT code, cycle_code, pi_code, title, abstract, science_category, "
            "CAST(requested_hours * 60 + 0.5 AS INTEGER), status, submitted_at, "
            "decided_at, created_at, updated_at FROM proposals",
            "DROP TABLE proposals",
            "ALTER TABLE proposals_new RENAME TO proposals",
            "CREATE INDEX proposals_cycle_idx ON proposals(cycle_code, status)",
            "CREATE INDEX proposals_pi_idx ON proposals(pi_code)",
            "CREATE TABLE allocations_new (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "proposal_code TEXT NOT NULL REFERENCES proposals(code), "
            "telescope_code TEXT NOT NULL REFERENCES telescopes(code), "
            "allocated_minutes INTEGER NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'awarded', created_at TEXT NOT NULL, "
            "updated_at TEXT NOT NULL, CHECK (allocated_minutes > 0))",
            "INSERT INTO allocations_new(id, proposal_code, telescope_code, "
            "allocated_minutes, status, created_at, updated_at) "
            "SELECT id, proposal_code, telescope_code, "
            "CAST(allocated_hours * 60 + 0.5 AS INTEGER), status, created_at, "
            "updated_at FROM allocations",
            "DROP TABLE allocations",
            "ALTER TABLE allocations_new RENAME TO allocations",
            "CREATE INDEX allocations_proposal_idx ON allocations(proposal_code, status)",
            "CREATE INDEX allocations_telescope_idx ON allocations(telescope_code, status)",
            # Telescope charging: 0 means the telescope is not charged for.
            "ALTER TABLE telescopes ADD COLUMN hourly_rate_cents "
            "INTEGER NOT NULL DEFAULT 0 CHECK (hourly_rate_cents >= 0)",
            # Targets and observing runs.
            """
            CREATE TABLE targets (
                code TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                ra_deg REAL NOT NULL,
                dec_deg REAL NOT NULL,
                magnitude REAL,
                object_type TEXT NOT NULL,
                catalogue TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'active',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (ra_deg >= 0 AND ra_deg < 360),
                CHECK (dec_deg >= -90 AND dec_deg <= 90),
                CHECK (magnitude IS NULL OR (magnitude >= -30 AND magnitude <= 40))
            )
            """,
            """
            CREATE TABLE observing_runs (
                code TEXT PRIMARY KEY,
                allocation_id INTEGER NOT NULL REFERENCES allocations(id),
                telescope_code TEXT NOT NULL REFERENCES telescopes(code),
                instrument_code TEXT REFERENCES instruments(code),
                observer_code TEXT NOT NULL REFERENCES investigators(code),
                starts_at TEXT NOT NULL,
                ends_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'scheduled',
                actual_minutes INTEGER,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (ends_at > starts_at),
                CHECK (actual_minutes IS NULL OR actual_minutes >= 0)
            )
            """,
            "CREATE INDEX runs_telescope_time_idx "
            "ON observing_runs(telescope_code, starts_at, ends_at)",
            "CREATE INDEX runs_instrument_time_idx "
            "ON observing_runs(instrument_code, starts_at, ends_at)",
            "CREATE INDEX runs_observer_time_idx "
            "ON observing_runs(observer_code, starts_at, ends_at)",
            "CREATE INDEX runs_allocation_idx ON observing_runs(allocation_id, status)",
            """
            CREATE TABLE run_targets (
                run_code TEXT NOT NULL REFERENCES observing_runs(code),
                target_code TEXT NOT NULL REFERENCES targets(code),
                sequence INTEGER NOT NULL,
                planned_minutes INTEGER NOT NULL,
                priority TEXT NOT NULL DEFAULT 'normal',
                status TEXT NOT NULL DEFAULT 'planned',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (run_code, target_code),
                UNIQUE (run_code, sequence),
                CHECK (sequence > 0),
                CHECK (planned_minutes > 0)
            )
            """,
            "CREATE INDEX run_targets_target_idx ON run_targets(target_code)",
        ),
    ),
    (
        4,
        (
            # Calibration, exposures, data products, and archive. Exact
            # units throughout: calibration exposure time is integer
            # milliseconds, exposure duration integer seconds, seeing and
            # airmass integer thousandths, sizes and capacities integer
            # bytes. File references are paths/URIs only; the bytes live
            # outside the database and checksums pin their identity.
            """
            CREATE TABLE calibration_plans (
                code TEXT PRIMARY KEY,
                instrument_code TEXT NOT NULL REFERENCES instruments(code),
                kind TEXT NOT NULL,
                cadence TEXT NOT NULL,
                required_count INTEGER NOT NULL,
                exposure_ms INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                valid_from TEXT,
                valid_until TEXT,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (required_count > 0),
                CHECK (exposure_ms > 0),
                CHECK (valid_from IS NULL OR valid_until IS NULL
                       OR valid_until >= valid_from)
            )
            """,
            "CREATE INDEX calibration_plans_instrument_idx "
            "ON calibration_plans(instrument_code, kind, status)",
            """
            CREATE TABLE calibration_frames (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                plan_code TEXT NOT NULL REFERENCES calibration_plans(code),
                run_code TEXT REFERENCES observing_runs(code),
                captured_at TEXT NOT NULL,
                file_path TEXT NOT NULL,
                checksum_sha256 TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'captured',
                quality_notes TEXT NOT NULL DEFAULT '',
                rejection_reason TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
            "CREATE INDEX calibration_frames_plan_idx "
            "ON calibration_frames(plan_code, status, captured_at)",
            "CREATE INDEX calibration_frames_run_idx ON calibration_frames(run_code)",
            """
            CREATE TABLE exposures (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_code TEXT NOT NULL REFERENCES observing_runs(code),
                target_code TEXT NOT NULL REFERENCES targets(code),
                instrument_code TEXT NOT NULL REFERENCES instruments(code),
                started_at TEXT NOT NULL,
                duration_seconds INTEGER NOT NULL,
                filter_name TEXT NOT NULL,
                readout_mode TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'planned',
                seeing_milli_arcsec INTEGER,
                airmass_milli INTEGER,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (duration_seconds > 0),
                CHECK (seeing_milli_arcsec IS NULL OR seeing_milli_arcsec > 0),
                CHECK (airmass_milli IS NULL
                       OR (airmass_milli >= 1000 AND airmass_milli <= 10000))
            )
            """,
            "CREATE INDEX exposures_run_idx ON exposures(run_code, started_at)",
            "CREATE INDEX exposures_target_idx ON exposures(target_code, status)",
            "CREATE INDEX exposures_instrument_idx " "ON exposures(instrument_code, started_at)",
            """
            CREATE TABLE archive_locations (
                code TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                medium TEXT NOT NULL,
                capacity_bytes INTEGER NOT NULL,
                used_bytes INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'active',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (capacity_bytes > 0),
                CHECK (used_bytes >= 0 AND used_bytes <= capacity_bytes)
            )
            """,
            """
            CREATE TABLE data_products (
                code TEXT PRIMARY KEY,
                exposure_id INTEGER REFERENCES exposures(id),
                run_code TEXT REFERENCES observing_runs(code),
                product_type TEXT NOT NULL,
                pipeline_name TEXT NOT NULL,
                pipeline_version TEXT NOT NULL,
                file_path TEXT NOT NULL,
                size_bytes INTEGER NOT NULL,
                checksum_sha256 TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'produced',
                proprietary_until TEXT,
                derived_from_code TEXT REFERENCES data_products(code),
                archive_location_code TEXT REFERENCES archive_locations(code),
                archived_at TEXT,
                created_by TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (size_bytes >= 0),
                CHECK (derived_from_code IS NULL OR derived_from_code != code),
                CHECK (status != 'archived' OR archive_location_code IS NOT NULL)
            )
            """,
            "CREATE INDEX data_products_run_idx ON data_products(run_code, status)",
            "CREATE INDEX data_products_exposure_idx ON data_products(exposure_id)",
            "CREATE INDEX data_products_type_idx ON data_products(product_type, status)",
            "CREATE INDEX data_products_derived_idx ON data_products(derived_from_code)",
            "CREATE INDEX data_products_location_idx "
            "ON data_products(archive_location_code, status)",
            "CREATE INDEX data_products_embargo_idx " "ON data_products(proprietary_until, status)",
        ),
    ),
)
