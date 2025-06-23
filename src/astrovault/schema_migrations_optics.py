"""Migration data, version 18: optics lifecycle and image quality.

Mirrors are code-keyed and belong to one telescope (their home optic
train); a partial unique index makes "one installed mirror per
telescope and role" a database invariant, not only a domain check, so
no writer can seat two primaries in one telescope. Mirror events and
cleanings are id-keyed append-only children; a cleaning row carries the
measured before/after reflectivity and the event log carries the
matching ``clean`` entry, both written in one transaction.

Image-quality readings scope to a site with an optional telescope
there (a DIMM belongs to the site, a science frame to a telescope) and
may link the environmental reading taken at the same instant; an
expression unique index keeps one reading per site/telescope/instant/
source even when the telescope is NULL. Throughput measurements are
one per instrument, filter, and date. Every quantity is an exact
integer in its declared unit (see ``vocab_optics``). Append-only:
released migrations are never edited. See ``schema.py``.

CHECK constraints restate the vocabularies at the database layer:
roles, substrates, coatings, statuses, event verbs, cleaning
methods, and image-quality sources are closed sets, and the
reflectivity, diameter, seeing, ellipticity, sky-brightness,
extinction, throughput, and zeropoint columns carry their declared
bounds. Event rows may carry a coating or measured reflectivity
only where the verb gives them meaning — a recoating result on
``coat``, a measurement on ``inspect`` or ``clean`` — so a stray
value cannot be stored where no reader would look for it. Foreign
keys point mirrors at their telescope, cleanings at their mirror
and optional staff operator, readings at their site, telescope,
and linked environmental reading, and measurements at their
instrument; the optics tables join the audit and health counts
like every other operational record.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

_TAIL = "notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL"
_COATINGS = "'aluminium', 'silver', 'gold', 'protected-silver', 'dielectric'"


def _child_table(name: str, columns: str, checks: str) -> str:
    """One id-keyed event/reading table with the shared tail."""
    return (
        f"CREATE TABLE {name} (id INTEGER PRIMARY KEY AUTOINCREMENT, {columns}, {_TAIL}, {checks})"
    )


OPTICS_MIGRATIONS: tuple[Migration, ...] = (
    (
        18,
        (
            "CREATE TABLE mirrors ("
            "code TEXT PRIMARY KEY, "
            "telescope_code TEXT NOT NULL REFERENCES telescopes(code), "
            "role TEXT NOT NULL, "
            "diameter_milli_m INTEGER NOT NULL, "
            "substrate TEXT NOT NULL, "
            "coating TEXT NOT NULL, "
            "coated_on TEXT NOT NULL, "
            "reflectivity_bps INTEGER NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'stored', "
            f"{_TAIL}, "
            "CHECK (role IN ('primary', 'secondary', 'tertiary', 'fold')), "
            "CHECK (diameter_milli_m BETWEEN 10 AND 40000), "
            "CHECK (substrate IN ('borosilicate', 'zerodur', 'ule', "
            "'fused-silica', 'silicon-carbide', 'beryllium', 'other')), "
            f"CHECK (coating IN ({_COATINGS})), "
            "CHECK (reflectivity_bps BETWEEN 1 AND 10000), "
            "CHECK (status IN ('installed', 'stored', 'in-coating', 'retired')))",
            "CREATE INDEX mirrors_telescope_idx ON mirrors(telescope_code, role, status, code)",
            "CREATE INDEX mirrors_status_idx ON mirrors(status, coated_on, code)",
            "CREATE UNIQUE INDEX mirrors_installed_unique_idx "
            "ON mirrors(telescope_code, role) WHERE status = 'installed'",
            _child_table(
                "mirror_events",
                "mirror_code TEXT NOT NULL REFERENCES mirrors(code), "
                "event TEXT NOT NULL, occurred_at TEXT NOT NULL, "
                "actor TEXT NOT NULL, "
                "coating TEXT, reflectivity_bps INTEGER",
                "CHECK (event IN ('install', 'remove', 'coat', 'clean', 'inspect')), "
                f"CHECK (coating IS NULL OR coating IN ({_COATINGS})), "
                "CHECK (reflectivity_bps IS NULL "
                "OR reflectivity_bps BETWEEN 1 AND 10000), "
                "CHECK (event IN ('coat', 'inspect') OR coating IS NULL), "
                "CHECK (event IN ('coat', 'inspect', 'clean') "
                "OR reflectivity_bps IS NULL)",
            ),
            "CREATE INDEX mirror_events_mirror_idx "
            "ON mirror_events(mirror_code, occurred_at, id)",
            _child_table(
                "mirror_cleanings",
                "mirror_code TEXT NOT NULL REFERENCES mirrors(code), "
                "cleaned_at TEXT NOT NULL, method TEXT NOT NULL, "
                "reflectivity_before_bps INTEGER NOT NULL, "
                "reflectivity_after_bps INTEGER NOT NULL, "
                "operator_staff_code TEXT REFERENCES staff_members(code)",
                "CHECK (method IN ('co2-snow', 'wet-wash', 'contact')), "
                "CHECK (reflectivity_before_bps BETWEEN 1 AND 10000), "
                "CHECK (reflectivity_after_bps BETWEEN 1 AND 10000)",
            ),
            "CREATE INDEX mirror_cleanings_mirror_idx "
            "ON mirror_cleanings(mirror_code, cleaned_at, id)",
            _child_table(
                "image_quality_readings",
                "site_code TEXT NOT NULL REFERENCES sites(code), "
                "telescope_code TEXT REFERENCES telescopes(code), "
                "recorded_at TEXT NOT NULL, "
                "seeing_milli_arcsec INTEGER NOT NULL, "
                "ellipticity_milli INTEGER, "
                "sky_brightness_milli_mag_per_arcsec2 INTEGER, "
                "extinction_milli_mag_per_airmass INTEGER, "
                "source TEXT NOT NULL, "
                "environmental_reading_id INTEGER "
                "REFERENCES environmental_readings(id)",
                "CHECK (seeing_milli_arcsec BETWEEN 1 AND 10000), "
                "CHECK (ellipticity_milli IS NULL "
                "OR ellipticity_milli BETWEEN 0 AND 1000), "
                "CHECK (sky_brightness_milli_mag_per_arcsec2 IS NULL "
                "OR sky_brightness_milli_mag_per_arcsec2 BETWEEN 8000 AND 28000), "
                "CHECK (extinction_milli_mag_per_airmass IS NULL "
                "OR extinction_milli_mag_per_airmass BETWEEN 0 AND 2000), "
                "CHECK (source IN ('dimm', 'monitor', 'science-frame', 'manual'))",
            ),
            "CREATE UNIQUE INDEX image_quality_unique_idx "
            "ON image_quality_readings(site_code, IFNULL(telescope_code, ''), "
            "recorded_at, source)",
            "CREATE INDEX image_quality_site_idx "
            "ON image_quality_readings(site_code, recorded_at, id)",
            "CREATE INDEX image_quality_telescope_idx "
            "ON image_quality_readings(telescope_code, recorded_at, id)",
            _child_table(
                "throughput_measurements",
                "instrument_code TEXT NOT NULL REFERENCES instruments(code), "
                "filter_name TEXT NOT NULL, measured_on TEXT NOT NULL, "
                "throughput_bps INTEGER NOT NULL, "
                "zeropoint_milli_mag INTEGER NOT NULL, "
                "extinction_milli_mag_per_airmass INTEGER",
                "UNIQUE (instrument_code, filter_name, measured_on), "
                "CHECK (throughput_bps BETWEEN 1 AND 10000), "
                "CHECK (zeropoint_milli_mag BETWEEN 0 AND 40000), "
                "CHECK (extinction_milli_mag_per_airmass IS NULL "
                "OR extinction_milli_mag_per_airmass BETWEEN 0 AND 2000)",
            ),
            "CREATE INDEX throughput_instrument_idx "
            "ON throughput_measurements(instrument_code, filter_name, measured_on, id)",
        ),
    ),
)
