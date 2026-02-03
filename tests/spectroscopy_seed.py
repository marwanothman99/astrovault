"""Shared spectroscopy scenario: two spectrographs, a camera, targets.

``spec-1`` is the working spectrograph with an active spectroscopy
configuration ``cfg-spec``; ``spec-2`` is a second spectrograph for
mismatch cases; ``cam-1`` is an imager every spectroscopy creator
must refuse. Targets are a star (``hd1``) and a galaxy (``m31``)
for feature/redshift work. Products and exposures are inserted
directly as fixture rows where a test needs provenance links —
their creation paths have their own suites, and rebuilding a
whole allocation/run chain per spectroscopy test would spend the
suite's time on fsyncs rather than assertions.

Fixture design
--------------
Two spectrographs and one camera exist so refusal paths
have somewhere to point: a lamp on the wrong instrument, a
solution for a camera, a configuration belonging to the
other spectrograph.  One target is a star and one a galaxy,
because feature tests need both a near-zero velocity and a
cosmological redshift without inventing objects per test.
The imaging configuration on the spectrograph exists to be
refused by name -- config_not_spectroscopy is a different
mistake from a configuration on another instrument, and the
fixture keeps both mistakes available.

Exposure and product rows are inserted directly rather than
built through their domains.  Their full creation chains --
allocations, proposals, pipeline runs -- would make every
spectroscopy test pay for unrelated setup and would couple
these tests to domains they do not exercise.  The inserted
rows satisfy the foreign keys and carry plausible values;
anything beyond that is the owning domain's test burden.
"""

from __future__ import annotations

from typing import Any

from astrovault import arc_lamps, config_activation, instrument_configs, instruments, targets
from astrovault.store import Store
from tests.conftest import ACTOR

STAMP = "2027-01-01T00:00:00Z"


def seed_spectroscopy(store: Store) -> None:
    instruments.create_instrument(
        store, actor=ACTOR, code="spec-1", name="Spectrograph One", kind="spectrograph"
    )
    instruments.create_instrument(
        store, actor=ACTOR, code="spec-2", name="Spectrograph Two", kind="spectrograph"
    )
    instruments.create_instrument(store, actor=ACTOR, code="cam-1", name="Camera", kind="imager")
    targets.create_target(
        store,
        actor=ACTOR,
        code="hd1",
        name="HD 1 (spectroscopy)",
        object_type="star",
        ra_deg=149.5,
        dec_deg=-29.0,
        magnitude=9.5,
    )
    targets.create_target(
        store,
        actor=ACTOR,
        code="m31",
        name="Andromeda Galaxy",
        object_type="galaxy",
        ra_deg=10.68,
        dec_deg=41.27,
        magnitude=3.4,
    )
    instrument_configs.create_config(
        store,
        actor=ACTOR,
        code="cfg-spec",
        instrument_code="spec-1",
        name="blue-grating",
        kind="spectroscopy",
        grating="1200g/mm",
    )
    config_activation.activate_config(store, actor=ACTOR, code="cfg-spec")
    instrument_configs.create_config(
        store,
        actor=ACTOR,
        code="cfg-spec-imaging",
        instrument_code="spec-1",
        name="acquisition",
        kind="imaging",
        filter_name="V",
    )
    instrument_configs.create_config(
        store,
        actor=ACTOR,
        code="cfg-cam",
        instrument_code="cam-1",
        name="imaging",
        kind="imaging",
        filter_name="V",
    )


def make_lamp(store: Store, code: str = "thar-1", **overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "code": code,
        "instrument_code": "spec-1",
        "lamp_type": "ThAr",
        "lifetime_hours": 100,
        "status": "installed",
        "installed_on": "2027-01-15",
    }
    values.update(overrides)
    return arc_lamps.create_lamp(store, actor=ACTOR, **values)


def insert_exposure(store: Store, instrument_code: str = "spec-1") -> int:
    """One fixture exposure row (run chain bypassed, see module note).

    The run row references an allocation/proposal chain only
    through foreign keys, so the fixture inserts the smallest
    chain SQLite will accept, in one transaction, reusing it on
    later calls.
    """
    with store.transaction():
        if not store.exists("observing_runs", "run-1"):
            store.conn.execute(
                "INSERT INTO sites (code, name, country, latitude_deg, longitude_deg,"
                " elevation_m, timezone, status, notes, created_at, updated_at)"
                " VALUES ('cerro-alto', 'Cerro Alto', 'Chile', -30.2, -70.7, 2200,"
                " 'UTC', 'active', '', ?, ?)",
                (STAMP, STAMP),
            )
            store.conn.execute(
                "INSERT INTO telescopes (code, site_code, name, aperture_m, focal_ratio,"
                " mount_type, status, notes, hourly_rate_cents, created_at, updated_at)"
                " VALUES ('tel-1', 'cerro-alto', 'Reflector', 2.2, 8, 'equatorial',"
                " 'operational', '', 0, ?, ?)",
                (STAMP, STAMP),
            )
            store.conn.execute(
                "INSERT INTO institutions (code, name, country, contact_email, status,"
                " created_at, updated_at)"
                " VALUES ('astro-inst', 'Institute', '', '', 'active', ?, ?)",
                (STAMP, STAMP),
            )
            store.conn.execute(
                "INSERT INTO investigators (code, institution_code, full_name, email,"
                " role, status, created_at, updated_at)"
                " VALUES ('pi-1', 'astro-inst', 'Pat', 'pi-1@example.org', 'observer',"
                " 'active', ?, ?)",
                (STAMP, STAMP),
            )
            store.conn.execute(
                "INSERT INTO observing_cycles (code, name, starts_on, ends_on, status,"
                " min_reviews, max_requested_minutes, proprietary_months,"
                " created_at, updated_at)"
                " VALUES ('cycle-1', '2027A', '2027-02-01', '2027-07-31', 'open',"
                " 1, 6000, 12, ?, ?)",
                (STAMP, STAMP),
            )
            store.conn.execute(
                "INSERT INTO proposals (code, cycle_code, pi_code, title, abstract,"
                " science_category, requested_minutes, status, min_altitude_tenths,"
                " max_airmass_tenths, max_moon_illumination_percent,"
                " min_moon_separation_tenths, twilight_level, created_at, updated_at)"
                " VALUES ('prop-1', 'cycle-1', 'pi-1', 'Spectra', 'We observe.',"
                " 'stellar', 600, 'accepted', 200, 20, 100, 0, 'astronomical', ?, ?)",
                (STAMP, STAMP),
            )
            cursor = store.conn.execute(
                "INSERT INTO allocations (proposal_code, telescope_code,"
                " allocated_minutes, status, charged_minutes, charge_unfunded,"
                " credit_refunded, created_at, updated_at)"
                " VALUES ('prop-1', 'tel-1', 600, 'awarded', 0, 0, 0, ?, ?)",
                (STAMP, STAMP),
            )
            store.conn.execute(
                "INSERT INTO observing_runs (code, allocation_id, telescope_code,"
                " instrument_code, observer_code, starts_at, ends_at, status, notes,"
                " created_at, updated_at)"
                " VALUES ('run-1', ?, 'tel-1', ?, 'pi-1', '2027-03-01T20:00:00Z',"
                " '2027-03-01T23:00:00Z', 'completed', '', ?, ?)",
                (cursor.lastrowid, instrument_code, STAMP, STAMP),
            )
        cursor = store.conn.execute(
            "INSERT INTO exposures (run_code, target_code, instrument_code, started_at,"
            " duration_seconds, filter_name, readout_mode, status, notes,"
            " created_at, updated_at)"
            " VALUES ('run-1', 'hd1', ?, '2027-03-01T20:05:00Z', 600, 'clear', 'slow',"
            " 'captured', '', ?, ?)",
            (instrument_code, STAMP, STAMP),
        )
        return int(cursor.lastrowid or 0)


def insert_product(store: Store, code: str = "spec-prod-1") -> str:
    """One fixture data-product row for feature provenance links."""
    with store.transaction():
        store.conn.execute(
            "INSERT INTO data_products (code, product_type, pipeline_name,"
            " pipeline_version, file_path, size_bytes, checksum_sha256, status,"
            " created_by, created_at, updated_at)"
            " VALUES (?, 'reduced', 'specpipe', '1.0', 'spectra/hd1.fits', 1024, ?,"
            " 'validated', 'ops-lead', ?, ?)",
            (code, "a" * 64, STAMP, STAMP),
        )
    return code
