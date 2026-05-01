"""Migration data, version 25: astrometry and position measurements.

``astrometric_solutions`` is the WCS-like transform one exposure
(or product, or neither, for a standalone reference frame) is
read through: field centre and reference pixel, plate scale,
rotation, fit RMS, and matched-star count, all exact integers.
The partial unique indexes make "one active solution per
exposure" and "one active solution per product" schema facts,
not conventions a racing activation could break; activation
supersedes the incumbent inside the same transaction, so the
index never sees two active rows even transiently outside it.

``position_measurements`` is the measured series proper motion
and parallax are fitted from: one target at one decimal epoch,
absolute position in micro-arcseconds, the east/north offsets
as given when the measurement arrived as offsets from the
target's nominal position, uncertainty, method, and quality.
The optional solution citation ties a measurement to the
transform its pixels were read through. Foreign keys point at
the existing registry -- targets, instruments, exposures,
products -- so astrometry never duplicates a name the registry
owns. Vocabulary columns carry CHECK constraints mirroring
``vocab_astrometry``. Append-only: released migrations are
never edited. See ``schema.py``.

Upgrade behaviour: no backfill. No plate solution or measured
position can be inferred from existing rows honestly -- a
target's catalogue coordinates are not a measurement series --
and an empty astrometry section on an upgraded database is the
truthful state; operators record solutions and measurements
explicitly, each act audited.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

ASTROMETRY_MIGRATIONS: tuple[Migration, ...] = (
    (
        25,
        (
            """
            CREATE TABLE astrometric_solutions (
                code TEXT PRIMARY KEY,
                exposure_id INTEGER REFERENCES exposures(id),
                product_code TEXT REFERENCES data_products(code),
                reference_catalogue TEXT NOT NULL,
                centre_ra_microarcsec INTEGER NOT NULL,
                centre_dec_microarcsec INTEGER NOT NULL,
                reference_pixel_x_milli INTEGER NOT NULL,
                reference_pixel_y_milli INTEGER NOT NULL,
                plate_scale_milli_arcsec_per_pixel INTEGER NOT NULL,
                rotation_milli_deg INTEGER NOT NULL,
                rms_milli_arcsec INTEGER NOT NULL,
                matched_stars INTEGER NOT NULL,
                image_width_pixels INTEGER NOT NULL,
                image_height_pixels INTEGER NOT NULL,
                epoch_micro_year INTEGER,
                status TEXT NOT NULL DEFAULT 'draft',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (status IN ('draft', 'active', 'superseded')),
                CHECK (centre_ra_microarcsec >= 0
                       AND centre_ra_microarcsec < 1296000000000),
                CHECK (centre_dec_microarcsec >= -324000000000
                       AND centre_dec_microarcsec <= 324000000000),
                CHECK (plate_scale_milli_arcsec_per_pixel > 0),
                CHECK (rotation_milli_deg > -180000
                       AND rotation_milli_deg <= 180000),
                CHECK (rms_milli_arcsec >= 0),
                CHECK (matched_stars >= 0),
                CHECK (image_width_pixels > 0 AND image_height_pixels > 0),
                CHECK (epoch_micro_year IS NULL OR epoch_micro_year > 0)
            )
            """,
            "CREATE INDEX astrometric_solutions_exposure_idx "
            "ON astrometric_solutions(exposure_id, status, code)",
            "CREATE INDEX astrometric_solutions_product_idx "
            "ON astrometric_solutions(product_code, status, code)",
            "CREATE UNIQUE INDEX astrometric_solutions_one_active_exposure "
            "ON astrometric_solutions(exposure_id) "
            "WHERE status = 'active' AND exposure_id IS NOT NULL",
            "CREATE UNIQUE INDEX astrometric_solutions_one_active_product "
            "ON astrometric_solutions(product_code) "
            "WHERE status = 'active' AND product_code IS NOT NULL",
            """
            CREATE TABLE position_measurements (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                target_code TEXT NOT NULL REFERENCES targets(code),
                epoch_micro_year INTEGER NOT NULL,
                ra_microarcsec INTEGER NOT NULL,
                dec_microarcsec INTEGER NOT NULL,
                ra_offset_microarcsec INTEGER,
                dec_offset_microarcsec INTEGER,
                uncertainty_milli_arcsec INTEGER NOT NULL,
                instrument_code TEXT REFERENCES instruments(code),
                method TEXT NOT NULL,
                quality TEXT NOT NULL DEFAULT 'good',
                solution_code TEXT REFERENCES astrometric_solutions(code),
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                CHECK (method IN ('centroid', 'psf-fit', 'cross-correlation',
                                  'manual', 'catalogue', 'differential')),
                CHECK (quality IN ('good', 'suspect', 'rejected')),
                CHECK (epoch_micro_year > 0),
                CHECK (ra_microarcsec >= 0 AND ra_microarcsec < 1296000000000),
                CHECK (dec_microarcsec >= -324000000000
                       AND dec_microarcsec <= 324000000000),
                CHECK (uncertainty_milli_arcsec > 0)
            )
            """,
            "CREATE INDEX position_measurements_target_idx "
            "ON position_measurements(target_code, epoch_micro_year, id)",
            "CREATE INDEX position_measurements_solution_idx "
            "ON position_measurements(solution_code, id)",
        ),
    ),
)
