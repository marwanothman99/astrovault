"""Migration data, version 9: staff operations.

Staff members with dated certifications, shifts with per-site staffing
requirements, segregated swap requests, handovers with items, and an
append-only night log (database triggers refuse UPDATE/DELETE, so an
entry can only be corrected by a later entry referencing it). Runs gain
an optional duty operator and incidents an optional assigned staff
member; both are nullable so existing rows keep their meaning.
Append-only: released migrations are never edited. See ``schema.py``.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

STAFF_MIGRATIONS: tuple[Migration, ...] = (
    (
        9,
        (
            """
            CREATE TABLE staff_members (
                code TEXT PRIMARY KEY,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                staff_role TEXT NOT NULL,
                home_site_code TEXT REFERENCES sites(code),
                status TEXT NOT NULL DEFAULT 'active',
                max_shift_minutes INTEGER NOT NULL DEFAULT 720,
                min_rest_minutes INTEGER NOT NULL DEFAULT 480,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (staff_role IN ('operator', 'engineer', 'astronomer-on-duty',
                    'safety-officer', 'manager', 'technician')),
                CHECK (status IN ('active', 'on-leave', 'departed')),
                CHECK (max_shift_minutes BETWEEN 30 AND 1440),
                CHECK (min_rest_minutes BETWEEN 0 AND 2880)
            )
            """,
            "CREATE INDEX staff_status_idx ON staff_members(status, staff_role)",
            "CREATE INDEX staff_home_site_idx ON staff_members(home_site_code, status)",
            """
            CREATE TABLE staff_certifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                staff_code TEXT NOT NULL REFERENCES staff_members(code),
                certification TEXT NOT NULL,
                issued_on TEXT NOT NULL,
                expires_on TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE (staff_code, certification, issued_on),
                CHECK (certification IN ('dome-operations', 'laser-safety', 'cryogenics',
                    'electrical', 'high-altitude', 'first-aid', 'instrument-specialist')),
                CHECK (expires_on > issued_on)
            )
            """,
            "CREATE INDEX certifications_staff_idx "
            "ON staff_certifications(staff_code, certification, expires_on)",
            """
            CREATE TABLE shifts (
                code TEXT PRIMARY KEY,
                site_code TEXT NOT NULL REFERENCES sites(code),
                staff_code TEXT NOT NULL REFERENCES staff_members(code),
                shift_kind TEXT NOT NULL,
                starts_at TEXT NOT NULL,
                ends_at TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'scheduled',
                required_certification TEXT,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (shift_kind IN ('night', 'day', 'maintenance', 'on-call',
                    'visitor-program')),
                CHECK (status IN ('scheduled', 'active', 'completed', 'cancelled', 'no-show')),
                CHECK (required_certification IS NULL OR required_certification IN
                    ('dome-operations', 'laser-safety', 'cryogenics', 'electrical',
                     'high-altitude', 'first-aid', 'instrument-specialist')),
                CHECK (ends_at > starts_at)
            )
            """,
            "CREATE INDEX shifts_staff_idx ON shifts(staff_code, status, starts_at, ends_at)",
            "CREATE INDEX shifts_site_idx ON shifts(site_code, shift_kind, status, starts_at)",
            """
            CREATE TABLE site_staffing_requirements (
                site_code TEXT NOT NULL REFERENCES sites(code),
                shift_kind TEXT NOT NULL,
                min_staff INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (site_code, shift_kind),
                CHECK (shift_kind IN ('night', 'day', 'maintenance', 'on-call',
                    'visitor-program')),
                CHECK (min_staff BETWEEN 0 AND 100)
            )
            """,
            """
            CREATE TABLE swap_requests (
                code TEXT PRIMARY KEY,
                shift_code TEXT NOT NULL REFERENCES shifts(code),
                requested_by TEXT NOT NULL REFERENCES staff_members(code),
                replacement_staff_code TEXT NOT NULL REFERENCES staff_members(code),
                status TEXT NOT NULL DEFAULT 'pending',
                reason TEXT NOT NULL DEFAULT '',
                rejection_reason TEXT NOT NULL DEFAULT '',
                decided_by TEXT,
                decided_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (status IN ('pending', 'approved', 'rejected', 'cancelled')),
                CHECK (requested_by != replacement_staff_code),
                CHECK (status != 'rejected' OR rejection_reason != '')
            )
            """,
            "CREATE INDEX swaps_shift_idx ON swap_requests(shift_code, status)",
            "CREATE INDEX swaps_status_idx ON swap_requests(status, created_at)",
            """
            CREATE TABLE handovers (
                code TEXT PRIMARY KEY,
                site_code TEXT NOT NULL REFERENCES sites(code),
                outgoing_staff_code TEXT NOT NULL REFERENCES staff_members(code),
                incoming_staff_code TEXT NOT NULL REFERENCES staff_members(code),
                outgoing_shift_code TEXT REFERENCES shifts(code),
                incoming_shift_code TEXT REFERENCES shifts(code),
                status TEXT NOT NULL DEFAULT 'open',
                summary TEXT NOT NULL,
                closed_by TEXT,
                closed_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (status IN ('open', 'closed')),
                CHECK (outgoing_staff_code != incoming_staff_code),
                CHECK (status != 'closed' OR closed_at IS NOT NULL)
            )
            """,
            "CREATE INDEX handovers_site_idx ON handovers(site_code, status, created_at)",
            """
            CREATE TABLE handover_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                handover_code TEXT NOT NULL REFERENCES handovers(code),
                text TEXT NOT NULL,
                severity TEXT NOT NULL DEFAULT 'minor',
                status TEXT NOT NULL DEFAULT 'open',
                incident_code TEXT REFERENCES incidents(code),
                acknowledged_by TEXT REFERENCES staff_members(code),
                acknowledged_at TEXT,
                resolved_by TEXT,
                resolved_at TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (severity IN ('minor', 'major', 'critical')),
                CHECK (status IN ('open', 'acknowledged', 'resolved')),
                CHECK (status = 'open' OR acknowledged_at IS NOT NULL
                       OR severity != 'critical')
            )
            """,
            "CREATE INDEX handover_items_idx ON handover_items(handover_code, status, severity)",
            """
            CREATE TABLE night_log_entries (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                site_code TEXT NOT NULL REFERENCES sites(code),
                log_date TEXT NOT NULL,
                author_staff_code TEXT NOT NULL REFERENCES staff_members(code),
                category TEXT NOT NULL,
                text TEXT NOT NULL,
                corrects_entry_id INTEGER REFERENCES night_log_entries(id),
                created_at TEXT NOT NULL,
                CHECK (category IN ('observation', 'weather', 'instrument', 'safety',
                    'visitor', 'maintenance', 'general')),
                CHECK (corrects_entry_id IS NULL OR corrects_entry_id != id)
            )
            """,
            "CREATE INDEX night_log_site_idx ON night_log_entries(site_code, log_date, id)",
            "CREATE TRIGGER night_log_no_update BEFORE UPDATE ON night_log_entries "
            "BEGIN SELECT RAISE(ABORT, 'night log entries are immutable'); END",
            "CREATE TRIGGER night_log_no_delete BEFORE DELETE ON night_log_entries "
            "BEGIN SELECT RAISE(ABORT, 'night log entries are immutable'); END",
            "ALTER TABLE observing_runs ADD COLUMN duty_operator_code "
            "TEXT REFERENCES staff_members(code)",
            "CREATE INDEX runs_duty_operator_idx ON observing_runs(duty_operator_code)",
            "ALTER TABLE incidents ADD COLUMN assigned_staff_code "
            "TEXT REFERENCES staff_members(code)",
            "CREATE INDEX incidents_assigned_staff_idx ON incidents(assigned_staff_code, status)",
        ),
    ),
)
