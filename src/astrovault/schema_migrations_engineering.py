"""Migration data, version 12: engineering telemetry and characterisation.

Telemetry channels scope to a site, telescope, or instrument exactly
like maintenance/interlocks (``safety_common.AssetScope``); readings
are exact integer milli-units with a quality flag and the breach level
computed at ingest, so aggregates are set-based conditional sums.
Alerts dedupe through a partial unique index over unresolved rows.
Pointing models are versioned per telescope with a partial unique
index keeping one active model; observations store the computed
residual in milli-arcseconds. Focus records and detector
characterisations carry exact integer units throughout (tenths,
milli-, micro-, basis points). Append-only: released migrations are
never edited. See ``schema.py``.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

_UNITS = (
    "'celsius', 'kelvin', 'percent', 'volts', 'amps', 'watts', 'pascals', "
    "'hectopascals', 'metres-per-second', 'arcseconds', 'millimetres', "
    "'counts', 'dimensionless'"
)
_FILTERS = "'clear', 'U', 'B', 'V', 'R', 'I', 'g', 'r', 'i', 'z', 'H-alpha', 'OIII', 'SII'"

ENGINEERING_MIGRATIONS: tuple[Migration, ...] = (
    (
        12,
        (
            f"""
            CREATE TABLE telemetry_channels (
                code TEXT PRIMARY KEY,
                scope_type TEXT NOT NULL,
                scope_code TEXT NOT NULL,
                name TEXT NOT NULL,
                unit TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                min_value_milli INTEGER NOT NULL,
                max_value_milli INTEGER NOT NULL,
                warn_low_milli INTEGER,
                warn_high_milli INTEGER,
                crit_low_milli INTEGER,
                crit_high_milli INTEGER,
                sampling_seconds INTEGER NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (scope_type IN ('site', 'telescope', 'instrument')),
                CHECK (unit IN ({_UNITS})),
                CHECK (status IN ('active', 'retired')),
                CHECK (min_value_milli < max_value_milli),
                CHECK (sampling_seconds BETWEEN 1 AND 86400),
                CHECK (crit_low_milli IS NULL OR crit_low_milli >= min_value_milli),
                CHECK (warn_low_milli IS NULL OR warn_low_milli >= min_value_milli),
                CHECK (warn_high_milli IS NULL OR warn_high_milli <= max_value_milli),
                CHECK (crit_high_milli IS NULL OR crit_high_milli <= max_value_milli),
                CHECK (crit_low_milli IS NULL OR warn_low_milli IS NULL
                       OR crit_low_milli <= warn_low_milli),
                CHECK (warn_low_milli IS NULL OR warn_high_milli IS NULL
                       OR warn_low_milli <= warn_high_milli),
                CHECK (warn_high_milli IS NULL OR crit_high_milli IS NULL
                       OR warn_high_milli <= crit_high_milli),
                CHECK (crit_low_milli IS NULL OR crit_high_milli IS NULL
                       OR crit_low_milli <= crit_high_milli)
            )
            """,
            "CREATE INDEX telemetry_channels_scope_idx "
            "ON telemetry_channels(scope_type, scope_code, status)",
            """
            CREATE TABLE telemetry_readings (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                channel_code TEXT NOT NULL REFERENCES telemetry_channels(code),
                recorded_at TEXT NOT NULL,
                value_milli INTEGER NOT NULL,
                quality TEXT NOT NULL DEFAULT 'good',
                breach_level TEXT NOT NULL DEFAULT 'none',
                created_at TEXT NOT NULL,
                UNIQUE (channel_code, recorded_at),
                CHECK (quality IN ('good', 'suspect', 'bad')),
                CHECK (breach_level IN ('none', 'warn', 'crit'))
            )
            """,
            "CREATE INDEX telemetry_readings_channel_idx "
            "ON telemetry_readings(channel_code, recorded_at, id)",
            "CREATE INDEX telemetry_readings_breach_idx "
            "ON telemetry_readings(breach_level, recorded_at)",
            """
            CREATE TABLE alerts (
                code TEXT PRIMARY KEY,
                channel_code TEXT NOT NULL REFERENCES telemetry_channels(code),
                severity TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'open',
                opened_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                breach_count INTEGER NOT NULL DEFAULT 1,
                last_value_milli INTEGER NOT NULL,
                acknowledged_by TEXT,
                acknowledged_at TEXT,
                resolved_at TEXT,
                resolution TEXT NOT NULL DEFAULT '',
                interlock_code TEXT REFERENCES safety_interlocks(code),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (severity IN ('warn', 'crit')),
                CHECK (status IN ('open', 'acknowledged', 'resolved')),
                CHECK (breach_count >= 1),
                CHECK (last_seen_at >= opened_at),
                CHECK (status != 'acknowledged' OR (acknowledged_by IS NOT NULL
                       AND acknowledged_at IS NOT NULL)),
                CHECK (status != 'resolved' OR (resolved_at IS NOT NULL
                       AND resolution != ''))
            )
            """,
            "CREATE UNIQUE INDEX alerts_unresolved_idx "
            "ON alerts(channel_code, severity) "
            "WHERE status IN ('open', 'acknowledged')",
            "CREATE INDEX alerts_status_idx ON alerts(status, severity, opened_at)",
            "CREATE INDEX alerts_channel_idx ON alerts(channel_code, status)",
            """
            CREATE TABLE pointing_models (
                code TEXT PRIMARY KEY,
                telescope_code TEXT NOT NULL REFERENCES telescopes(code),
                version INTEGER NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft',
                azimuth_offset_microdeg INTEGER NOT NULL DEFAULT 0,
                altitude_offset_microdeg INTEGER NOT NULL DEFAULT 0,
                collimation_microdeg INTEGER NOT NULL DEFAULT 0,
                flexure_sin_microdeg INTEGER NOT NULL DEFAULT 0,
                flexure_cos_microdeg INTEGER NOT NULL DEFAULT 0,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE (telescope_code, version),
                CHECK (version >= 1),
                CHECK (status IN ('draft', 'active', 'superseded'))
            )
            """,
            "CREATE UNIQUE INDEX pointing_models_active_idx "
            "ON pointing_models(telescope_code) WHERE status = 'active'",
            "CREATE INDEX pointing_models_telescope_idx "
            "ON pointing_models(telescope_code, status, version)",
            """
            CREATE TABLE pointing_observations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                model_code TEXT NOT NULL REFERENCES pointing_models(code),
                target_code TEXT REFERENCES targets(code),
                recorded_at TEXT NOT NULL,
                commanded_alt_microdeg INTEGER NOT NULL,
                commanded_az_microdeg INTEGER NOT NULL,
                measured_alt_microdeg INTEGER NOT NULL,
                measured_az_microdeg INTEGER NOT NULL,
                residual_milli_arcsec INTEGER NOT NULL,
                created_at TEXT NOT NULL,
                CHECK (commanded_alt_microdeg BETWEEN 0 AND 90000000),
                CHECK (measured_alt_microdeg BETWEEN 0 AND 90000000),
                CHECK (commanded_az_microdeg BETWEEN 0 AND 359999999),
                CHECK (measured_az_microdeg BETWEEN 0 AND 359999999),
                CHECK (residual_milli_arcsec >= 0)
            )
            """,
            "CREATE INDEX pointing_observations_model_idx "
            "ON pointing_observations(model_code, recorded_at, id)",
            f"""
            CREATE TABLE focus_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                telescope_code TEXT NOT NULL REFERENCES telescopes(code),
                instrument_code TEXT REFERENCES instruments(code),
                recorded_at TEXT NOT NULL,
                temperature_tenths INTEGER NOT NULL,
                focus_position INTEGER NOT NULL,
                fwhm_milli_arcsec INTEGER NOT NULL,
                filter_name TEXT,
                created_at TEXT NOT NULL,
                CHECK (temperature_tenths BETWEEN -800 AND 600),
                CHECK (fwhm_milli_arcsec BETWEEN 1 AND 100000),
                CHECK (filter_name IS NULL OR filter_name IN ({_FILTERS}))
            )
            """,
            "CREATE INDEX focus_records_telescope_idx "
            "ON focus_records(telescope_code, recorded_at, id)",
            "CREATE INDEX focus_records_instrument_idx "
            "ON focus_records(instrument_code, recorded_at)",
            """
            CREATE TABLE detector_characterisations (
                code TEXT PRIMARY KEY,
                instrument_code TEXT NOT NULL REFERENCES instruments(code),
                measured_on TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'draft',
                gain_milli INTEGER NOT NULL,
                read_noise_milli INTEGER NOT NULL,
                dark_current_micro INTEGER NOT NULL,
                full_well_electrons INTEGER NOT NULL,
                linearity_deviation_bps INTEGER NOT NULL,
                bad_pixel_count INTEGER NOT NULL,
                total_pixel_count INTEGER,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (status IN ('draft', 'accepted')),
                CHECK (gain_milli BETWEEN 1 AND 1000000),
                CHECK (read_noise_milli BETWEEN 0 AND 1000000),
                CHECK (dark_current_micro BETWEEN 0 AND 1000000000),
                CHECK (full_well_electrons BETWEEN 1 AND 1000000000),
                CHECK (linearity_deviation_bps BETWEEN 0 AND 10000),
                CHECK (bad_pixel_count >= 0),
                CHECK (total_pixel_count IS NULL OR total_pixel_count >= 1),
                CHECK (total_pixel_count IS NULL
                       OR bad_pixel_count <= total_pixel_count)
            )
            """,
            "CREATE INDEX detector_characterisations_instrument_idx "
            "ON detector_characterisations(instrument_code, status, measured_on)",
        ),
    ),
)
