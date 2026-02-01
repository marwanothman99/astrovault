"""Migration data, version 23: spectroscopy calibration and features.

``arc_lamps`` tracks each calibration lamp on a spectrograph with
its rated lifetime in hours and accumulated usage in exact
minutes; ``lamp_usage_log`` is the append-only manual usage
record those minutes accumulate from (one entry per lamp per
instant, optionally tied to the exposure that burned the arc).
``lamp_lines`` is the line catalogue fits identify against:
reference rows seeded from the declared catalogue in
``lamp_reference`` and custom rows an operator adds, unique per
lamp type, wavelength, species, and source so seeding twice is a
no-op rather than a duplicate catalogue.

``wavelength_solutions`` stores one polynomial per row with
coefficients in integer nano-units of a milli-angstrom (see
``vocab_spectroscopy``); the partial unique index on
``(instrument_code, COALESCE(config_code, ''))`` where the status
is active is the backstop that makes two active solutions for
one instrument and configuration impossible under any writer,
while a configuration-less solution and a configured one may
both be active because they calibrate different setups.
``wave_solution_matches`` keeps the pixel/wavelength pairs a fit
was made from, with their residuals, so the fit is auditable
rather than a bare coefficient set.

``spectral_features`` records measured emission/absorption
features against an optional target, product, and instrument,
with rest wavelength, equivalent width, FWHM, and SNR in exact
milli-units and redshift/velocity derived at record time from
the rest wavelength. Foreign keys point at the existing
registry — instruments, configs, targets, products, exposures —
so spectroscopy never duplicates a name the registry owns.
Status and vocabulary columns carry CHECK constraints mirroring
``vocab_spectroscopy``, so even a hand-written SQL session cannot
store a lamp type or status the domain would refuse to read
back. Append-only: released migrations are never edited. See
``schema.py``.

Schema choices worth recording
------------------------------
Coefficients are four integer columns rather than a JSON
blob or a child table.  Four columns make the degree check a
constraint the database can state, keep every solution row
self-contained for export, and avoid a join on the hottest
read in the domain -- applying the active solution.  A child
table would generalise to higher degrees, but the degree cap
is a physical choice, not an accident, so the schema is
allowed to know it.

Match rows carry their residual as stored at fit time.  The
residual is derivable from the coefficients, but storing it
freezes the fit report against later coefficient corrections
-- which are themselves forbidden, yet belt and braces cost
one integer column.  More importantly, the stored residual
is what the operator saw when deciding to activate, and
that historical fact is not derivable from anything else.

The partial unique index on active solutions is the schema
doing domain work.  Application code checks first and gives
the friendly error, but the index is what makes two active
solutions unrepresentable even if a future code path forgets
the check.  Constraints that mirror vocabularies serve the
same purpose: the database refuses a lamp type the code
would never write, so a hand-edited row cannot invent one.

Foreign keys point at codes, matching the rest of the
schema, because codes are the identifiers operators type and
audit entries quote.  A surrogate key would make every
payload translation an opportunity to report the wrong lamp.

Upgrade behaviour
-----------------
The migration runs inside the same transaction discipline
as its predecessors, so a database either gains all six
tables and their indexes or none of them.  There is no
backfill: no lamp, solution, or feature can be inferred
from existing rows honestly, and an empty spectroscopy
section on an upgraded database is the truthful state.
Operators seed catalogues and register lamps explicitly
after upgrading, each act audited, rather than discovering
that the upgrade invented a calibration history for them.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

SPECTROSCOPY_MIGRATIONS: tuple[Migration, ...] = (
    (
        23,
        (
            """
            CREATE TABLE arc_lamps (
                code TEXT PRIMARY KEY,
                instrument_code TEXT NOT NULL REFERENCES instruments(code),
                lamp_type TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'spare',
                installed_on TEXT,
                lifetime_hours INTEGER NOT NULL,
                used_minutes INTEGER NOT NULL DEFAULT 0,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (lamp_type IN ('ThAr', 'Ne', 'Ar', 'Xe', 'HgCd', 'He')),
                CHECK (status IN ('installed', 'spare', 'failed', 'retired')),
                CHECK (lifetime_hours > 0),
                CHECK (used_minutes >= 0)
            )
            """,
            "CREATE INDEX arc_lamps_instrument_idx " "ON arc_lamps(instrument_code, status, code)",
            "CREATE INDEX arc_lamps_status_idx ON arc_lamps(status, code)",
            """
            CREATE TABLE lamp_usage_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lamp_code TEXT NOT NULL REFERENCES arc_lamps(code),
                used_at TEXT NOT NULL,
                minutes INTEGER NOT NULL,
                exposure_id INTEGER REFERENCES exposures(id),
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (minutes > 0),
                UNIQUE (lamp_code, used_at)
            )
            """,
            "CREATE INDEX lamp_usage_log_lamp_idx ON lamp_usage_log(lamp_code, used_at, id)",
            """
            CREATE TABLE lamp_lines (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lamp_type TEXT NOT NULL,
                wavelength_milli_angstrom INTEGER NOT NULL,
                relative_intensity INTEGER NOT NULL,
                species TEXT NOT NULL,
                source TEXT NOT NULL DEFAULT 'custom',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (lamp_type IN ('ThAr', 'Ne', 'Ar', 'Xe', 'HgCd', 'He')),
                CHECK (source IN ('reference', 'custom')),
                CHECK (wavelength_milli_angstrom > 0),
                CHECK (relative_intensity > 0),
                UNIQUE (lamp_type, wavelength_milli_angstrom, species, source)
            )
            """,
            "CREATE INDEX lamp_lines_type_idx "
            "ON lamp_lines(lamp_type, wavelength_milli_angstrom, id)",
            "CREATE INDEX lamp_lines_wavelength_idx "
            "ON lamp_lines(wavelength_milli_angstrom, id)",
            """
            CREATE TABLE wavelength_solutions (
                code TEXT PRIMARY KEY,
                instrument_code TEXT NOT NULL REFERENCES instruments(code),
                config_code TEXT REFERENCES instrument_configs(code),
                lamp_code TEXT REFERENCES arc_lamps(code),
                degree INTEGER NOT NULL,
                coeff0_nano INTEGER NOT NULL,
                coeff1_nano INTEGER NOT NULL DEFAULT 0,
                coeff2_nano INTEGER NOT NULL DEFAULT 0,
                coeff3_nano INTEGER NOT NULL DEFAULT 0,
                pixel_min_milli INTEGER NOT NULL,
                pixel_max_milli INTEGER NOT NULL,
                rms_milli_angstrom INTEGER NOT NULL DEFAULT 0,
                max_residual_milli_angstrom INTEGER NOT NULL DEFAULT 0,
                line_count INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'draft',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (degree BETWEEN 1 AND 3),
                CHECK (status IN ('draft', 'active', 'superseded')),
                CHECK (pixel_min_milli >= 0),
                CHECK (pixel_max_milli > pixel_min_milli),
                CHECK (rms_milli_angstrom >= 0),
                CHECK (max_residual_milli_angstrom >= 0),
                CHECK (line_count >= 0)
            )
            """,
            "CREATE INDEX wavelength_solutions_instrument_idx "
            "ON wavelength_solutions(instrument_code, config_code, status, code)",
            "CREATE UNIQUE INDEX wavelength_solutions_active_idx "
            "ON wavelength_solutions(instrument_code, COALESCE(config_code, '')) "
            "WHERE status = 'active'",
            """
            CREATE TABLE wave_solution_matches (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                solution_code TEXT NOT NULL REFERENCES wavelength_solutions(code),
                pixel_milli INTEGER NOT NULL,
                wavelength_milli_angstrom INTEGER NOT NULL,
                residual_milli_angstrom INTEGER NOT NULL,
                lamp_line_id INTEGER REFERENCES lamp_lines(id),
                species TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (pixel_milli >= 0),
                CHECK (wavelength_milli_angstrom > 0),
                UNIQUE (solution_code, pixel_milli, wavelength_milli_angstrom)
            )
            """,
            "CREATE INDEX wave_solution_matches_solution_idx "
            "ON wave_solution_matches(solution_code, pixel_milli, id)",
            """
            CREATE TABLE spectral_features (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                target_code TEXT REFERENCES targets(code),
                product_code TEXT REFERENCES data_products(code),
                instrument_code TEXT REFERENCES instruments(code),
                observed_at TEXT,
                wavelength_milli_angstrom INTEGER NOT NULL,
                rest_wavelength_milli_angstrom INTEGER,
                kind TEXT NOT NULL,
                element TEXT NOT NULL DEFAULT '',
                equivalent_width_milli_angstrom INTEGER,
                fwhm_milli_angstrom INTEGER,
                snr_milli INTEGER,
                redshift_micro INTEGER,
                velocity_milli_m_s INTEGER,
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (kind IN ('emission', 'absorption')),
                CHECK (wavelength_milli_angstrom > 0),
                CHECK (rest_wavelength_milli_angstrom IS NULL
                       OR rest_wavelength_milli_angstrom > 0),
                CHECK (fwhm_milli_angstrom IS NULL OR fwhm_milli_angstrom > 0),
                CHECK (snr_milli IS NULL OR snr_milli > 0)
            )
            """,
            "CREATE INDEX spectral_features_target_idx "
            "ON spectral_features(target_code, wavelength_milli_angstrom, id)",
            "CREATE INDEX spectral_features_product_idx "
            "ON spectral_features(product_code, wavelength_milli_angstrom, id)",
            "CREATE INDEX spectral_features_wavelength_idx "
            "ON spectral_features(wavelength_milli_angstrom, id)",
        ),
    ),
)
