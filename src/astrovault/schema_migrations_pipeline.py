"""Migration data, version 10: instrument configs, pipeline, outbox.

Instrument configurations are versioned per instrument and name, with at
most one active configuration per instrument and kind enforced by a
partial unique index (activation retires the previous active row in the
same transaction; the index is the backstop). Exposures gain an optional
configuration reference. Pipeline jobs reference the product, exposure,
or run they process and the product they produced, and depend on other
jobs through an explicit pair table. The notification outbox stores
rendered messages with a unique dedupe key; suppressed addresses are a
separate table consulted at enqueue time. Append-only: released
migrations are never edited. See ``schema.py``.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

PIPELINE_MIGRATIONS: tuple[Migration, ...] = (
    (
        10,
        (
            """
            CREATE TABLE instrument_configs (
                code TEXT PRIMARY KEY,
                instrument_code TEXT NOT NULL REFERENCES instruments(code),
                name TEXT NOT NULL,
                kind TEXT NOT NULL,
                filter_name TEXT,
                grating TEXT NOT NULL DEFAULT '',
                readout_mode TEXT NOT NULL DEFAULT 'slow',
                binning_x INTEGER NOT NULL DEFAULT 1,
                binning_y INTEGER NOT NULL DEFAULT 1,
                gain_milli INTEGER NOT NULL DEFAULT 1000,
                default_exposure_seconds INTEGER,
                status TEXT NOT NULL DEFAULT 'draft',
                version INTEGER NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE (instrument_code, name, version),
                CHECK (kind IN ('imaging', 'spectroscopy', 'photometry', 'polarimetry')),
                CHECK (status IN ('draft', 'active', 'retired')),
                CHECK (filter_name IS NULL OR filter_name IN
                    ('clear', 'U', 'B', 'V', 'R', 'I', 'g', 'r', 'i', 'z',
                     'H-alpha', 'OIII', 'SII')),
                CHECK (readout_mode IN
                    ('slow', 'fast', 'windowed', 'binned-2x2', 'binned-3x3')),
                CHECK (binning_x BETWEEN 1 AND 8),
                CHECK (binning_y BETWEEN 1 AND 8),
                CHECK (gain_milli BETWEEN 1 AND 1000000),
                CHECK (default_exposure_seconds IS NULL
                       OR default_exposure_seconds BETWEEN 1 AND 86400),
                CHECK (version >= 1)
            )
            """,
            "CREATE UNIQUE INDEX instrument_configs_one_active_idx "
            "ON instrument_configs(instrument_code, kind) WHERE status = 'active'",
            "CREATE INDEX instrument_configs_instrument_idx "
            "ON instrument_configs(instrument_code, kind, status, name, version)",
            "ALTER TABLE exposures ADD COLUMN config_code "
            "TEXT REFERENCES instrument_configs(code)",
            "CREATE INDEX exposures_config_idx ON exposures(config_code)",
            """
            CREATE TABLE pipeline_jobs (
                code TEXT PRIMARY KEY,
                product_code TEXT REFERENCES data_products(code),
                exposure_id INTEGER REFERENCES exposures(id),
                run_code TEXT REFERENCES observing_runs(code),
                pipeline_name TEXT NOT NULL,
                pipeline_version TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'queued',
                priority TEXT NOT NULL DEFAULT 'normal',
                queued_at TEXT NOT NULL,
                started_at TEXT,
                finished_at TEXT,
                attempt_count INTEGER NOT NULL DEFAULT 1,
                max_attempts INTEGER NOT NULL DEFAULT 3,
                claimed_by TEXT,
                heartbeat_at TEXT,
                failure_reason TEXT NOT NULL DEFAULT '',
                last_failure_reason TEXT NOT NULL DEFAULT '',
                output_product_code TEXT REFERENCES data_products(code),
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')),
                CHECK (priority IN ('critical', 'high', 'normal', 'low')),
                CHECK (attempt_count BETWEEN 1 AND 100),
                CHECK (max_attempts BETWEEN 1 AND 100),
                CHECK (attempt_count <= max_attempts),
                CHECK (product_code IS NOT NULL OR exposure_id IS NOT NULL
                       OR run_code IS NOT NULL),
                CHECK (status != 'running' OR (claimed_by IS NOT NULL
                       AND started_at IS NOT NULL)),
                CHECK (status != 'queued' OR claimed_by IS NULL),
                CHECK (status NOT IN ('succeeded', 'failed', 'cancelled')
                       OR finished_at IS NOT NULL),
                CHECK (status != 'failed' OR failure_reason != ''),
                CHECK (output_product_code IS NULL OR status = 'succeeded')
            )
            """,
            "CREATE INDEX pipeline_jobs_queue_idx "
            "ON pipeline_jobs(status, priority, queued_at, code)",
            "CREATE INDEX pipeline_jobs_run_idx ON pipeline_jobs(run_code, status)",
            "CREATE INDEX pipeline_jobs_product_idx ON pipeline_jobs(product_code, status)",
            "CREATE INDEX pipeline_jobs_exposure_idx ON pipeline_jobs(exposure_id, status)",
            "CREATE INDEX pipeline_jobs_claimed_idx ON pipeline_jobs(claimed_by, status)",
            """
            CREATE TABLE job_dependencies (
                job_code TEXT NOT NULL REFERENCES pipeline_jobs(code),
                depends_on_code TEXT NOT NULL REFERENCES pipeline_jobs(code),
                created_at TEXT NOT NULL,
                PRIMARY KEY (job_code, depends_on_code),
                CHECK (job_code != depends_on_code)
            )
            """,
            "CREATE INDEX job_dependencies_depends_idx "
            "ON job_dependencies(depends_on_code, job_code)",
            """
            CREATE TABLE notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL,
                recipient_email TEXT NOT NULL,
                subject TEXT NOT NULL,
                body TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                dedupe_key TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                sent_at TEXT,
                attempts INTEGER NOT NULL DEFAULT 0,
                last_error TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL,
                CHECK (kind IN ('proposal-decided', 'allocation-awarded',
                    'run-reminder', 'incident-critical', 'invoice-issued',
                    'invoice-overdue', 'booking-confirmed',
                    'maintenance-scheduled')),
                CHECK (status IN ('pending', 'sent', 'failed', 'suppressed')),
                CHECK (attempts >= 0),
                CHECK (status != 'sent' OR sent_at IS NOT NULL)
            )
            """,
            "CREATE INDEX notifications_status_idx ON notifications(status, created_at, id)",
            "CREATE INDEX notifications_recipient_idx "
            "ON notifications(recipient_email, status, id)",
            "CREATE INDEX notifications_kind_idx ON notifications(kind, status, id)",
            """
            CREATE TABLE suppressed_emails (
                email TEXT PRIMARY KEY,
                reason TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
            """,
        ),
    ),
)
