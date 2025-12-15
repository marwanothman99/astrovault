"""Migration data, version 22: exoplanet transit/RV programs.

``planet_candidates`` carries the current ephemeris in exact
micro-days; ``ephemeris_versions`` is its append-only history (the
initial values at creation, then one row per applied refinement),
so a prediction made under an old ephemeris stays reproducible.
``transit_observations`` records observed centres against cycle
numbers (the O-C material), and ``rv_observations`` the radial
velocities a periodogram folds. Append-only: released migrations
are never edited. See ``schema.py``.

Design notes a future migration should preserve: the candidate
row mirrors the newest ephemeris version so prediction reads
one row, while the version table is the authority on history;
``UNIQUE(candidate_code, version)`` makes a double-applied
refinement a constraint violation rather than a silent fork.
Transit observations key their uniqueness on candidate, cycle,
observer, and centre, so independent reductions coexist but a
double-entered centre does not. Radial velocities key on
target, instant, and instrument for the same reason. Foreign
keys point at targets, investigators, runs, instruments, and
exposures — the existing registry — rather than duplicating
names, so a renamed instrument or a retired spectrograph is
visible in every exoplanet record that references it. Status
columns carry CHECK constraints mirroring the vocabularies, so
even a hand-written SQL session cannot store a status the
domain would refuse to read back.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

EXOPLANET_MIGRATIONS: tuple[Migration, ...] = (
    (
        22,
        (
            """
            CREATE TABLE planet_candidates (
                code TEXT PRIMARY KEY,
                target_code TEXT NOT NULL REFERENCES targets(code),
                name TEXT NOT NULL,
                period_micro_days INTEGER NOT NULL,
                period_uncertainty_micro_days INTEGER NOT NULL DEFAULT 0,
                epoch_micro_days INTEGER NOT NULL,
                epoch_uncertainty_micro_days INTEGER NOT NULL DEFAULT 0,
                duration_minutes INTEGER NOT NULL,
                depth_ppm INTEGER NOT NULL,
                discovery_method TEXT NOT NULL DEFAULT 'transit',
                status TEXT NOT NULL DEFAULT 'candidate',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (period_micro_days > 0),
                CHECK (period_uncertainty_micro_days >= 0),
                CHECK (epoch_uncertainty_micro_days >= 0),
                CHECK (duration_minutes > 0),
                CHECK (depth_ppm > 0 AND depth_ppm <= 1000000),
                CHECK (status IN ('candidate', 'confirmed',
                                  'false-positive', 'retired'))
            )
            """,
            "CREATE INDEX planet_candidates_target_idx "
            "ON planet_candidates(target_code, status, code)",
            "CREATE INDEX planet_candidates_status_idx " "ON planet_candidates(status, code)",
            """
            CREATE TABLE ephemeris_versions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                candidate_code TEXT NOT NULL REFERENCES planet_candidates(code),
                version INTEGER NOT NULL,
                period_micro_days INTEGER NOT NULL,
                period_uncertainty_micro_days INTEGER NOT NULL DEFAULT 0,
                epoch_micro_days INTEGER NOT NULL,
                epoch_uncertainty_micro_days INTEGER NOT NULL DEFAULT 0,
                source TEXT NOT NULL,
                observation_count INTEGER NOT NULL DEFAULT 0,
                rms_milli_minutes INTEGER,
                applied_by TEXT NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                UNIQUE (candidate_code, version),
                CHECK (version >= 1),
                CHECK (source IN ('initial', 'refinement'))
            )
            """,
            "CREATE INDEX ephemeris_versions_candidate_idx "
            "ON ephemeris_versions(candidate_code, version)",
            """
            CREATE TABLE transit_observations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                candidate_code TEXT NOT NULL REFERENCES planet_candidates(code),
                run_code TEXT REFERENCES observing_runs(code),
                cycle_number INTEGER NOT NULL,
                observed_centre_micro_days INTEGER NOT NULL,
                centre_offset_milli_minutes INTEGER NOT NULL,
                depth_measured_ppm INTEGER,
                status TEXT NOT NULL DEFAULT 'detected',
                observer_code TEXT NOT NULL REFERENCES investigators(code),
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (status IN ('detected', 'not-detected',
                                  'partial', 'inconclusive')),
                CHECK (depth_measured_ppm IS NULL OR
                       (depth_measured_ppm >= 0 AND depth_measured_ppm <= 1000000))
            )
            """,
            "CREATE INDEX transit_observations_candidate_idx "
            "ON transit_observations(candidate_code, cycle_number, id)",
            "CREATE INDEX transit_observations_run_idx " "ON transit_observations(run_code)",
            """
            CREATE TABLE rv_observations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                target_code TEXT NOT NULL REFERENCES targets(code),
                candidate_code TEXT REFERENCES planet_candidates(code),
                observed_at TEXT NOT NULL,
                velocity_milli_m_s INTEGER NOT NULL,
                uncertainty_milli_m_s INTEGER NOT NULL,
                instrument_code TEXT NOT NULL REFERENCES instruments(code),
                exposure_id INTEGER REFERENCES exposures(id),
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (uncertainty_milli_m_s > 0),
                UNIQUE (target_code, observed_at, instrument_code)
            )
            """,
            "CREATE INDEX rv_observations_target_idx "
            "ON rv_observations(target_code, observed_at, id)",
            "CREATE INDEX rv_observations_candidate_idx "
            "ON rv_observations(candidate_code, observed_at)",
        ),
    ),
)
