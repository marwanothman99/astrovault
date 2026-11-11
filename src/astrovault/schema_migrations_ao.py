"""Migration data, version 29: adaptive optics and laser guide stars.

``ao_systems`` is one adaptive-optics system on one telescope, with
an optional instrument link, deformable-mirror actuator count,
wavefront-sensor kind vocabulary, loop rate in whole hertz, and the
operational/maintenance/offline lifecycle. ``ao_performance`` is one
measured performance row: Strehl in basis points, residual rms in
nanometres, seeing in milli-arcseconds, guide-star magnitude in
milli-magnitudes, whether the loop was closed, and the science
wavelength when stated, unique per system and instant so a night
cannot carry two contradictory measurements at one timestamp.

``guide_stars`` is one registry with two kinds. A natural guide star
links a catalogue target and states magnitude; a laser guide star
links its AO system and states laser power in tenths of a watt and
wavelength in nanometres. The kind-shape CHECK makes the two shapes
mutually exclusive in the database itself, and a partial unique
index keeps one natural guide-star declaration per target.
``laser_shutters`` is the append-only shutter event log (opened /
closed, actor, reason) from which current shutter state derives.
``aircraft_avoidance_windows`` declares site windows during which
laser propagation is refused, with an active/cancelled lifecycle so
standing down and resuming are both history. ``laser_propagations``
is one propagation session: window, exact minutes, requested-by,
segregated approved-by, propagated-by, and a planned / approved /
completed / cancelled lifecycle; the segregation CHECK repeats the
domain rule so a hand-edited row cannot approve its own request.

``ao_sessions`` is one correction session on one system, optionally
linked to an observing run and a guide star, with the guide-star
kind stated even when it is ``none``; aggregates derive from
performance rows in the window, never stored. ``ao_error_budgets``
declares the five error terms in nanometres for one system, with an
active/superseded lifecycle; the root-sum-square total and dominant
term derive at read time. Vocabulary columns carry CHECK constraints
mirroring ``vocab_ao``. Append-only: released migrations are never
edited. See ``schema.py``.

Upgrade behaviour: no backfill. No AO system, guide star, or laser
can be inferred from existing telescopes, instruments, or targets --
a telescope row does not say whether a deformable mirror sits in
its beam -- so an empty adaptive-optics section on an upgraded
database is the truthful state, and operators declare hardware
explicitly, each act audited.

Why the checks live in the schema too
-------------------------------------
Domain validation refuses bad statements with typed errors, but the
CHECK constraints repeat the vocabularies, bounds, and kind shapes
in the database itself, so a hand-edited row or a future import path
cannot store a Strehl above perfection, a natural guide star with a
laser power, a completed session with no end, or a self-approved
propagation. The propagation segregation check is the load-bearing
one: laser safety approval is exactly the record a later audit must
be able to trust without trusting the code that wrote it.

Index choices
-------------
Performance rows are indexed by system and instant because every
aggregate reads one system's rows inside one window; the unique
constraint on the same pair doubles as that index. Sessions carry
indexes on system, run, and guide star because list filters and the
overlap check all enter through one of those three doors.
Propagation sessions index their guide star for the overlap check
and the accumulated-minutes total. Shutter events index guide star
and time together because current state is the latest event for one
laser. Avoidance windows index site and window because the gate asks
one question -- does any active window at this site cover this
session -- and asks it on every propagation attempt.

What the schema refuses on its own
----------------------------------
Domain code validates first and speaks in typed errors, but the
schema repeats the invariants that must survive a hand-edited row:
the guide-star kind shape, one natural star per target, approved-by
differing from requested-by, completed sessions carrying an end, and
kind-none sessions carrying no star. A database that can represent
an impossible state eventually will, usually during a manual repair
at the worst possible hour; these constraints make the repair fail
loudly instead of corrupting quietly.

Foreign keys point at codes, not row ids
---------------------------------------
Code-keyed tables reference each other by code throughout the
registry, and migration 29 follows suit: a session names its system
and guide star by the codes operators type. Event and session rows
that operators address by id -- shutter events, propagations,
avoidance windows -- carry integer keys, matching how the CLI
addresses them.

Migration 29 is additive only
-----------------------------
No existing table changes shape; a version-28 database upgrades by
gaining tables, indexes, and nothing else.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

AO_MIGRATIONS: tuple[Migration, ...] = (
    (
        29,
        (
            """
            CREATE TABLE ao_systems (
                code TEXT PRIMARY KEY,
                telescope_code TEXT NOT NULL REFERENCES telescopes(code),
                instrument_code TEXT REFERENCES instruments(code),
                name TEXT NOT NULL,
                actuators INTEGER NOT NULL,
                wfs_kind TEXT NOT NULL,
                loop_rate_hz INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'operational',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (wfs_kind IN ('shack-hartmann', 'pyramid', 'curvature')),
                CHECK (status IN ('operational', 'maintenance', 'offline')),
                CHECK (actuators >= 1 AND actuators <= 100000),
                CHECK (loop_rate_hz >= 1 AND loop_rate_hz <= 20000)
            )
            """,
            "CREATE INDEX ao_systems_telescope_idx ON ao_systems(telescope_code, code)",
            "CREATE INDEX ao_systems_instrument_idx ON ao_systems(instrument_code, code)",
            "CREATE INDEX ao_systems_status_idx ON ao_systems(status, code)",
            """
            CREATE TABLE ao_performance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ao_system_code TEXT NOT NULL REFERENCES ao_systems(code),
                recorded_at TEXT NOT NULL,
                strehl_bps INTEGER NOT NULL,
                residual_rms_nm INTEGER NOT NULL,
                seeing_milli_arcsec INTEGER NOT NULL,
                guide_star_magnitude_milli INTEGER NOT NULL,
                loop_closed INTEGER NOT NULL DEFAULT 0,
                wavelength_nm INTEGER,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (strehl_bps >= 0 AND strehl_bps <= 10000),
                CHECK (residual_rms_nm >= 0 AND residual_rms_nm <= 100000),
                CHECK (seeing_milli_arcsec >= 1 AND seeing_milli_arcsec <= 10000),
                CHECK (guide_star_magnitude_milli >= -10000
                       AND guide_star_magnitude_milli <= 30000),
                CHECK (loop_closed IN (0, 1)),
                CHECK (wavelength_nm IS NULL
                       OR (wavelength_nm >= 100 AND wavelength_nm <= 20000)),
                UNIQUE (ao_system_code, recorded_at)
            )
            """,
            "CREATE INDEX ao_performance_system_idx "
            "ON ao_performance(ao_system_code, recorded_at, id)",
            """
            CREATE TABLE guide_stars (
                code TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                name TEXT NOT NULL,
                target_code TEXT REFERENCES targets(code),
                ao_system_code TEXT REFERENCES ao_systems(code),
                magnitude_milli INTEGER,
                laser_power_tenths_w INTEGER,
                wavelength_nm INTEGER,
                status TEXT NOT NULL DEFAULT 'operational',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (kind IN ('natural', 'laser')),
                CHECK (status IN ('operational', 'maintenance', 'offline')),
                CHECK (magnitude_milli IS NULL
                       OR (magnitude_milli >= -10000 AND magnitude_milli <= 30000)),
                CHECK (laser_power_tenths_w IS NULL
                       OR (laser_power_tenths_w >= 1 AND laser_power_tenths_w <= 10000)),
                CHECK (wavelength_nm IS NULL
                       OR (wavelength_nm >= 200 AND wavelength_nm <= 2000)),
                CHECK (
                    (kind = 'natural' AND target_code IS NOT NULL
                     AND magnitude_milli IS NOT NULL AND ao_system_code IS NULL
                     AND laser_power_tenths_w IS NULL AND wavelength_nm IS NULL)
                    OR
                    (kind = 'laser' AND ao_system_code IS NOT NULL
                     AND laser_power_tenths_w IS NOT NULL AND wavelength_nm IS NOT NULL
                     AND target_code IS NULL AND magnitude_milli IS NULL)
                )
            )
            """,
            "CREATE UNIQUE INDEX guide_stars_natural_target_idx "
            "ON guide_stars(target_code) WHERE kind = 'natural'",
            "CREATE INDEX guide_stars_kind_idx ON guide_stars(kind, status, code)",
            "CREATE INDEX guide_stars_system_idx ON guide_stars(ao_system_code, code)",
            """
            CREATE TABLE laser_shutters (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guide_star_code TEXT NOT NULL REFERENCES guide_stars(code),
                event TEXT NOT NULL,
                occurred_at TEXT NOT NULL,
                actor TEXT NOT NULL,
                reason TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (event IN ('opened', 'closed'))
            )
            """,
            "CREATE INDEX laser_shutters_star_idx "
            "ON laser_shutters(guide_star_code, occurred_at, id)",
            """
            CREATE TABLE aircraft_avoidance_windows (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                site_code TEXT NOT NULL REFERENCES sites(code),
                starts_at TEXT NOT NULL,
                ends_at TEXT NOT NULL,
                reason TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (status IN ('active', 'cancelled')),
                CHECK (ends_at > starts_at)
            )
            """,
            "CREATE INDEX aircraft_avoidance_site_idx "
            "ON aircraft_avoidance_windows(site_code, starts_at, id)",
            "CREATE INDEX aircraft_avoidance_status_idx "
            "ON aircraft_avoidance_windows(status, starts_at, id)",
            """
            CREATE TABLE laser_propagations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                guide_star_code TEXT NOT NULL REFERENCES guide_stars(code),
                starts_at TEXT NOT NULL,
                ends_at TEXT NOT NULL,
                minutes INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'planned',
                requested_by TEXT NOT NULL,
                approved_by TEXT,
                approved_at TEXT,
                propagated_by TEXT,
                propagated_at TEXT,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (status IN ('planned', 'approved', 'completed', 'cancelled')),
                CHECK (ends_at > starts_at),
                CHECK (minutes >= 1 AND minutes <= 1440),
                CHECK (approved_by IS NULL OR approved_by <> requested_by),
                CHECK ((status IN ('approved', 'completed') AND approved_by IS NOT NULL)
                       OR (status IN ('planned', 'cancelled')))
            )
            """,
            "CREATE INDEX laser_propagations_star_idx "
            "ON laser_propagations(guide_star_code, starts_at, id)",
            "CREATE INDEX laser_propagations_status_idx "
            "ON laser_propagations(status, starts_at, id)",
            """
            CREATE TABLE ao_sessions (
                code TEXT PRIMARY KEY,
                ao_system_code TEXT NOT NULL REFERENCES ao_systems(code),
                run_code TEXT REFERENCES observing_runs(code),
                guide_star_code TEXT REFERENCES guide_stars(code),
                guide_star_kind TEXT NOT NULL DEFAULT 'none',
                starts_at TEXT NOT NULL,
                ends_at TEXT,
                status TEXT NOT NULL DEFAULT 'open',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (guide_star_kind IN ('natural', 'laser', 'none')),
                CHECK (status IN ('open', 'completed', 'cancelled')),
                CHECK ((status = 'completed' AND ends_at IS NOT NULL AND ends_at > starts_at)
                       OR (status IN ('open', 'cancelled') AND ends_at IS NULL)),
                CHECK (guide_star_kind <> 'none' OR guide_star_code IS NULL)
            )
            """,
            "CREATE INDEX ao_sessions_system_idx ON ao_sessions(ao_system_code, starts_at, code)",
            "CREATE INDEX ao_sessions_run_idx ON ao_sessions(run_code, code)",
            "CREATE INDEX ao_sessions_status_idx ON ao_sessions(status, starts_at, code)",
            """
            CREATE TABLE ao_error_budgets (
                code TEXT PRIMARY KEY,
                ao_system_code TEXT NOT NULL REFERENCES ao_systems(code),
                name TEXT NOT NULL,
                fitting_nm INTEGER NOT NULL,
                temporal_nm INTEGER NOT NULL,
                measurement_nm INTEGER NOT NULL,
                aliasing_nm INTEGER NOT NULL,
                anisoplanatism_nm INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (status IN ('active', 'superseded')),
                CHECK (fitting_nm >= 0 AND fitting_nm <= 100000),
                CHECK (temporal_nm >= 0 AND temporal_nm <= 100000),
                CHECK (measurement_nm >= 0 AND measurement_nm <= 100000),
                CHECK (aliasing_nm >= 0 AND aliasing_nm <= 100000),
                CHECK (anisoplanatism_nm >= 0 AND anisoplanatism_nm <= 100000)
            )
            """,
            "CREATE INDEX ao_error_budgets_system_idx "
            "ON ao_error_budgets(ao_system_code, status, code)",
        ),
    ),
)
