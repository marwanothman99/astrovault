"""Migration data, version 26: minor planets and occultations.

``minor_planets`` is the orbital-element catalogue: one row
per object, elements in exact integers (milli-AU, micro
eccentricity, milli-degrees, micro-year epoch, milli
magnitude H), designation unique so one object cannot enter
twice under two codes. ``occultation_events`` is one
predicted stellar occultation by one minor planet: star
target, predicted instant, shadow width and velocity, and
probability in basis points. ``occultation_reports`` is one
station's outcome -- positive with exact-second
disappearance/reappearance, derived duration and chord, or
negative with those fields null by CHECK constraint, so a
negative report cannot carry a chord it did not measure.
One report per observer per site per event is a unique
index, not a convention. Vocabulary columns carry CHECK
constraints mirroring ``vocab_minor_planets``. Append-only:
released migrations are never edited. See ``schema.py``.

Upgrade behaviour: no backfill. No orbital element or
occultation prediction can be inferred from existing rows;
an empty minor-planet section on an upgraded database is
the truthful state, and operators record objects and
predictions explicitly, each act audited.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

MINOR_PLANET_MIGRATIONS: tuple[Migration, ...] = (
    (
        26,
        (
            """
            CREATE TABLE minor_planets (
                code TEXT PRIMARY KEY,
                designation TEXT NOT NULL,
                name TEXT NOT NULL DEFAULT '',
                a_milli_au INTEGER NOT NULL,
                e_micro INTEGER NOT NULL,
                i_milli_deg INTEGER NOT NULL,
                node_milli_deg INTEGER NOT NULL,
                peri_milli_deg INTEGER NOT NULL,
                mean_anomaly_milli_deg INTEGER NOT NULL,
                epoch_micro_year INTEGER NOT NULL,
                h_milli INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'unnumbered',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (status IN ('numbered', 'unnumbered', 'lost')),
                CHECK (a_milli_au >= 100 AND a_milli_au <= 100000),
                CHECK (e_micro >= 0 AND e_micro <= 899999),
                CHECK (i_milli_deg >= 0 AND i_milli_deg <= 180000),
                CHECK (node_milli_deg >= 0 AND node_milli_deg <= 359999),
                CHECK (peri_milli_deg >= 0 AND peri_milli_deg <= 359999),
                CHECK (mean_anomaly_milli_deg >= 0
                       AND mean_anomaly_milli_deg <= 359999),
                CHECK (epoch_micro_year >= 1800000000
                       AND epoch_micro_year <= 2200000000),
                CHECK (h_milli >= -5000 AND h_milli <= 35000)
            )
            """,
            "CREATE UNIQUE INDEX minor_planets_designation_idx " "ON minor_planets(designation)",
            "CREATE INDEX minor_planets_status_idx " "ON minor_planets(status, code)",
            """
            CREATE TABLE occultation_events (
                code TEXT PRIMARY KEY,
                minor_planet_code TEXT NOT NULL
                    REFERENCES minor_planets(code),
                target_code TEXT NOT NULL REFERENCES targets(code),
                predicted_at TEXT NOT NULL,
                shadow_width_km INTEGER NOT NULL,
                shadow_velocity_milli_km_s INTEGER NOT NULL,
                probability_bps INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'predicted',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (status IN ('predicted', 'observed',
                                  'missed', 'cancelled')),
                CHECK (shadow_width_km >= 1
                       AND shadow_width_km <= 100000),
                CHECK (shadow_velocity_milli_km_s >= 100
                       AND shadow_velocity_milli_km_s <= 200000),
                CHECK (probability_bps >= 0
                       AND probability_bps <= 10000)
            )
            """,
            "CREATE INDEX occultation_events_planet_idx "
            "ON occultation_events(minor_planet_code, predicted_at, code)",
            "CREATE INDEX occultation_events_target_idx "
            "ON occultation_events(target_code, predicted_at, code)",
            "CREATE INDEX occultation_events_status_idx "
            "ON occultation_events(status, predicted_at, code)",
            """
            CREATE TABLE occultation_reports (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_code TEXT NOT NULL
                    REFERENCES occultation_events(code),
                site_code TEXT NOT NULL REFERENCES sites(code),
                station TEXT NOT NULL DEFAULT '',
                observer TEXT NOT NULL,
                outcome TEXT NOT NULL,
                disappearance_at TEXT,
                reappearance_at TEXT,
                duration_seconds INTEGER,
                chord_length_milli_km INTEGER,
                cross_track_offset_km INTEGER NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (outcome IN ('positive', 'negative')),
                CHECK (cross_track_offset_km >= -100000
                       AND cross_track_offset_km <= 100000),
                CHECK (
                    (outcome = 'positive'
                     AND disappearance_at IS NOT NULL
                     AND reappearance_at IS NOT NULL
                     AND duration_seconds > 0
                     AND duration_seconds <= 3600
                     AND chord_length_milli_km > 0)
                    OR
                    (outcome = 'negative'
                     AND disappearance_at IS NULL
                     AND reappearance_at IS NULL
                     AND duration_seconds IS NULL
                     AND chord_length_milli_km IS NULL)
                )
            )
            """,
            "CREATE UNIQUE INDEX occultation_reports_observer_idx "
            "ON occultation_reports(event_code, site_code, observer)",
            "CREATE INDEX occultation_reports_event_idx "
            "ON occultation_reports(event_code, outcome, id)",
            "CREATE INDEX occultation_reports_site_idx " "ON occultation_reports(site_code, id)",
        ),
    ),
)
