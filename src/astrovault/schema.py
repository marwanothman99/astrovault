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
        "targets",
        "observing_runs",
        "calibration_plans",
        "data_products",
        "archive_locations",
    }
)
