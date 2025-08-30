"""Migration data, version 13: surveys, transients, and ToO follow-up.

Survey fields and transient events store sky positions as exact integer
micro-arcseconds; radius/uncertainty are integer tenths of an arcminute
and magnitude integer milli-magnitudes. Survey programs carry an exact
whole-hour cadence and a schedule anchor (the first generated visit
instant) so cadence compliance is deterministic. Follow-up requests
record the requesting actor for segregated approval and the run they
scheduled/interrupted.

The run ``interrupted`` status needs no ``observing_runs`` rebuild (its
status column has never had a CHECK constraint); migration 13 only adds
the interruption record columns. The notifications table is rebuilt to
widen its kind CHECK with ``run-interrupted`` (the documented SQLite
table-rebuild procedure; the store disables foreign keys around the
migration and checks them before commit). Append-only: released
migrations are never edited. See ``schema.py``.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

_SOURCES = (
    "'gravitational-wave', 'gamma-ray-burst', 'supernova', 'asteroid', "
    "'neutrino', 'manual', 'other'"
)
_CLASSIFICATIONS = (
    "'unclassified', 'supernova', 'kilonova', 'gamma-ray-burst', "
    "'asteroid', 'comet', 'variable-star', 'other'"
)
_NOTIFICATION_COLUMNS = (
    "id INTEGER PRIMARY KEY AUTOINCREMENT",
    "kind TEXT NOT NULL",
    "recipient_email TEXT NOT NULL",
    "subject TEXT NOT NULL",
    "body TEXT NOT NULL",
    "status TEXT NOT NULL DEFAULT 'pending'",
    "dedupe_key TEXT NOT NULL UNIQUE",
    "created_at TEXT NOT NULL",
    "sent_at TEXT",
    "attempts INTEGER NOT NULL DEFAULT 0",
    "last_error TEXT NOT NULL DEFAULT ''",
    "updated_at TEXT NOT NULL",
)
_NOTIFICATION_KINDS = (
    "'proposal-decided', 'allocation-awarded', 'run-reminder', "
    "'incident-critical', 'invoice-issued', 'invoice-overdue', "
    "'booking-confirmed', 'maintenance-scheduled', 'run-interrupted'"
)

# Every code-keyed table in this migration shares the notes/timestamp
# tail; declaring it once keeps the five table definitions about what
# differs between them.
_TAIL = ("notes TEXT NOT NULL DEFAULT ''", "created_at TEXT NOT NULL", "updated_at TEXT NOT NULL")
_RA_CHECK = "CHECK (ra_microarcsec BETWEEN 0 AND 1295999999999)"
_DEC_CHECK = "CHECK (dec_microarcsec BETWEEN -324000000000 AND 324000000000)"


def _table(name: str, columns: tuple[str, ...], *checks: str) -> str:
    """One CREATE TABLE from column definitions and CHECK clauses."""
    body = ", ".join((*columns, *_TAIL, *checks))
    return f"CREATE TABLE {name} ({body})"


SURVEY_MIGRATIONS: tuple[Migration, ...] = (
    (
        13,
        (
            _table(
                "survey_fields",
                (
                    "code TEXT PRIMARY KEY",
                    "name TEXT NOT NULL",
                    "ra_microarcsec INTEGER NOT NULL",
                    "dec_microarcsec INTEGER NOT NULL",
                    "radius_arcmin_tenths INTEGER NOT NULL",
                    "priority INTEGER NOT NULL DEFAULT 3",
                    "status TEXT NOT NULL DEFAULT 'active'",
                ),
                _RA_CHECK,
                _DEC_CHECK,
                "CHECK (radius_arcmin_tenths BETWEEN 1 AND 108000)",
                "CHECK (priority BETWEEN 1 AND 5)",
                "CHECK (status IN ('active', 'paused', 'completed'))",
            ),
            "CREATE INDEX survey_fields_status_idx ON survey_fields(status, priority, code)",
            _table(
                "survey_programs",
                (
                    "code TEXT PRIMARY KEY",
                    "field_code TEXT NOT NULL REFERENCES survey_fields(code)",
                    "telescope_code TEXT NOT NULL REFERENCES telescopes(code)",
                    "instrument_code TEXT REFERENCES instruments(code)",
                    "config_code TEXT REFERENCES instrument_configs(code)",
                    "cadence_hours INTEGER NOT NULL",
                    "visits_planned INTEGER NOT NULL",
                    "visit_minutes INTEGER NOT NULL DEFAULT 60",
                    "status TEXT NOT NULL DEFAULT 'draft'",
                    "starts_on TEXT NOT NULL",
                    "ends_on TEXT NOT NULL",
                    "schedule_anchor_at TEXT",
                ),
                "CHECK (cadence_hours BETWEEN 1 AND 8760)",
                "CHECK (visits_planned BETWEEN 1 AND 10000)",
                "CHECK (visit_minutes BETWEEN 1 AND 1440)",
                "CHECK (status IN ('draft', 'active', 'paused', 'completed', 'cancelled'))",
                "CHECK (ends_on >= starts_on)",
                "CHECK (config_code IS NULL OR instrument_code IS NOT NULL)",
            ),
            "CREATE INDEX survey_programs_field_idx ON survey_programs(field_code, status, code)",
            "CREATE INDEX survey_programs_telescope_idx "
            "ON survey_programs(telescope_code, status, starts_on)",
            _table(
                "survey_visits",
                (
                    "id INTEGER PRIMARY KEY AUTOINCREMENT",
                    "program_code TEXT NOT NULL REFERENCES survey_programs(code)",
                    "scheduled_at TEXT NOT NULL",
                    "status TEXT NOT NULL DEFAULT 'scheduled'",
                    "run_code TEXT REFERENCES observing_runs(code)",
                    "actual_at TEXT",
                ),
                "UNIQUE (program_code, scheduled_at)",
                "CHECK (status IN ('scheduled', 'completed', 'missed', "
                "'weather-lost', 'cancelled'))",
                "CHECK (status != 'completed' OR actual_at IS NOT NULL)",
            ),
            "CREATE INDEX survey_visits_program_idx "
            "ON survey_visits(program_code, scheduled_at, id)",
            "CREATE INDEX survey_visits_status_idx ON survey_visits(status, scheduled_at)",
            "CREATE INDEX survey_visits_run_idx ON survey_visits(run_code)",
            _table(
                "transient_events",
                (
                    "code TEXT PRIMARY KEY",
                    "source TEXT NOT NULL",
                    "discovered_at TEXT NOT NULL",
                    "ra_microarcsec INTEGER NOT NULL",
                    "dec_microarcsec INTEGER NOT NULL",
                    "magnitude_milli INTEGER",
                    "uncertainty_arcmin_tenths INTEGER NOT NULL",
                    "status TEXT NOT NULL DEFAULT 'new'",
                    "classification TEXT NOT NULL DEFAULT 'unclassified'",
                ),
                f"CHECK (source IN ({_SOURCES}))",
                _RA_CHECK,
                _DEC_CHECK,
                "CHECK (magnitude_milli IS NULL OR magnitude_milli BETWEEN -30000 AND 40000)",
                "CHECK (uncertainty_arcmin_tenths BETWEEN 0 AND 108000)",
                "CHECK (status IN ('new', 'triaged', 'following', 'closed', 'rejected'))",
                f"CHECK (classification IN ({_CLASSIFICATIONS}))",
            ),
            "CREATE INDEX transient_events_status_idx "
            "ON transient_events(status, discovered_at, code)",
            "CREATE INDEX transient_events_source_idx "
            "ON transient_events(source, status, discovered_at)",
            _table(
                "followup_requests",
                (
                    "code TEXT PRIMARY KEY",
                    "event_code TEXT NOT NULL REFERENCES transient_events(code)",
                    "proposal_code TEXT REFERENCES proposals(code)",
                    "allocation_id INTEGER REFERENCES allocations(id)",
                    "telescope_code TEXT NOT NULL REFERENCES telescopes(code)",
                    "instrument_code TEXT REFERENCES instruments(code)",
                    "requested_minutes INTEGER NOT NULL",
                    "status TEXT NOT NULL DEFAULT 'requested'",
                    "requested_by TEXT NOT NULL",
                    "approved_by TEXT",
                    "decided_at TEXT",
                    "decline_reason TEXT NOT NULL DEFAULT ''",
                    "expires_at TEXT NOT NULL",
                    "run_code TEXT REFERENCES observing_runs(code)",
                    "interrupted_run_code TEXT REFERENCES observing_runs(code)",
                    "completed_at TEXT",
                ),
                "CHECK (requested_minutes BETWEEN 1 AND 1440)",
                "CHECK (status IN ('requested', 'approved', 'scheduled', "
                "'completed', 'declined', 'expired'))",
                "CHECK (status != 'approved' OR approved_by IS NOT NULL)",
                "CHECK (status NOT IN ('scheduled', 'completed') OR run_code IS NOT NULL)",
                "CHECK (status != 'completed' OR completed_at IS NOT NULL)",
                "CHECK (status != 'declined' OR decline_reason != '')",
            ),
            "CREATE INDEX followup_requests_event_idx "
            "ON followup_requests(event_code, status, code)",
            "CREATE INDEX followup_requests_status_idx "
            "ON followup_requests(status, expires_at, code)",
            "CREATE INDEX followup_requests_telescope_idx "
            "ON followup_requests(telescope_code, status)",
            "CREATE UNIQUE INDEX followup_requests_run_idx "
            "ON followup_requests(run_code) WHERE run_code IS NOT NULL",
            # Interruption record on the victim run (status vocabulary
            # widening itself needs no rebuild: no CHECK on status).
            "ALTER TABLE observing_runs ADD COLUMN interrupted_at TEXT",
            "ALTER TABLE observing_runs ADD COLUMN interruption_reason TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE observing_runs ADD COLUMN interrupted_by_followup_code TEXT "
            "REFERENCES followup_requests(code)",
            "CREATE INDEX runs_interrupted_idx "
            "ON observing_runs(status, interrupted_by_followup_code)",
            # Rebuild notifications to widen the kind CHECK.
            "CREATE TABLE notifications_new ("
            + ", ".join(_NOTIFICATION_COLUMNS)
            + f", CHECK (kind IN ({_NOTIFICATION_KINDS}))"
            + ", CHECK (status IN ('pending', 'sent', 'failed', 'suppressed'))"
            + ", CHECK (attempts >= 0)"
            + ", CHECK (status != 'sent' OR sent_at IS NOT NULL))",
            "INSERT INTO notifications_new(id, kind, recipient_email, subject, "
            "body, status, dedupe_key, created_at, sent_at, attempts, "
            "last_error, updated_at) "
            "SELECT id, kind, recipient_email, subject, body, status, "
            "dedupe_key, created_at, sent_at, attempts, last_error, "
            "updated_at FROM notifications",
            "DROP TABLE notifications",
            "ALTER TABLE notifications_new RENAME TO notifications",
            "CREATE INDEX notifications_status_idx ON notifications(status, created_at, id)",
            "CREATE INDEX notifications_recipient_idx "
            "ON notifications(recipient_email, status, id)",
            "CREATE INDEX notifications_kind_idx ON notifications(kind, status, id)",
        ),
    ),
)
