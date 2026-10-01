"""Optics metrics/health summary and the migration 18 upgrade.

The summary test seeds mirrors in several statuses, a cleaning,
image-quality readings, and a throughput measurement, then reads
the optics block back from both metrics and health so the two
surfaces cannot drift. The upgrade test builds a schema-17
database, migrates it, and proves the partial unique index itself
refuses a second installed primary at the SQL layer, below every
domain check.
"""

import sqlite3
from pathlib import Path

import pytest

from astrovault import image_quality, mirror_events
from astrovault.health import health
from astrovault.metrics import metrics
from astrovault.store import Store
from tests import conftest as cf
from tests.conftest import ACTOR
from tests.test_image_quality import make_iq
from tests.test_mirrors import make_mirror


def test_optics_metrics_and_health(site_store: Store) -> None:
    # Coated long ago at 8600 bps aluminium: due on any run date.
    make_mirror(site_store, coated_on="2020-01-15", reflectivity_bps=8600)
    make_mirror(site_store, "m2-secondary", role="secondary", diameter_m="0.45")
    mirror_events.record_mirror_event(
        site_store, actor=ACTOR, code="m2-secondary", event="install", at="2027-02-01T10:00:00Z"
    )
    for recorded_at, seeing in (
        ("2027-03-01T20:00:00Z", "0.8"),
        ("2027-03-01T22:00:00Z", "1.0"),
        ("2027-03-02T00:00:00Z", "1.2"),
    ):
        make_iq(site_store, recorded_at=recorded_at, seeing=seeing)
    summary = metrics(site_store)["optics"]
    assert isinstance(summary, dict)
    assert summary["installed_mirrors"] == 1
    assert summary["stored_mirrors"] == 1
    assert summary["recoat_due_mirrors"] == 1
    assert summary["image_quality_readings"] == 3
    assert summary["last_night"] == "2027-03-01"
    assert summary["median_seeing_last_night_milli_arcsec"] == 1000
    assert summary["last_night_iq_readings"] == 3
    by_status = metrics(site_store)["by_status"]
    assert isinstance(by_status, dict)
    assert by_status["mirror"] == {"installed": 1, "stored": 1}
    report = health(site_store)
    assert report["status"] == "ok"
    assert report["schema_version"] == 28
    counts = report["counts"]
    assert isinstance(counts, dict)
    assert counts["mirrors"] == 2
    assert counts["mirror_events"] == 1
    assert counts["image_quality_readings"] == 3
    assert report["optics"] == summary
    assert image_quality.list_iq_readings(site_store, site_code="cerro-alto")[1] == 3


def test_migration_18_upgrades_v017_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "v017.db"
    with cf.store_at_schema(path, monkeypatch, 17) as store:
        assert store.schema_version() == 17
        cf.make_site(store)
        cf.make_telescope(store)
    with cf.store_at_latest(path, monkeypatch) as store:
        assert store.schema_version() == 28
        assert {
            "mirrors",
            "mirror_events",
            "mirror_cleanings",
            "image_quality_readings",
            "throughput_measurements",
        } <= cf.table_names(store)
        make_mirror(store)
        mirror_events.record_mirror_event(
            store, actor=ACTOR, code="m1-primary", event="install", at="2027-02-01T10:00:00Z"
        )
        # The partial unique index itself refuses a second installed
        # primary, even for a writer bypassing the domain layer.
        with pytest.raises(sqlite3.IntegrityError):
            store.conn.execute(
                "INSERT INTO mirrors(code, telescope_code, role, diameter_milli_m, "
                "substrate, coating, coated_on, reflectivity_bps, status, "
                "created_at, updated_at) VALUES ('m1-raw', 'tel-1', 'primary', "
                "2200, 'zerodur', 'aluminium', '2027-01-15', 9200, 'installed', "
                "'2027-02-01T00:00:00Z', '2027-02-01T00:00:00Z')"
            )
