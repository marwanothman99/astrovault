"""Spectroscopy in metrics/health/Prometheus and migration 23.
Summary counts are asserted against a hand-built scene --
known lamps in known states, one lamp past ninety percent,
solutions in each status, features with and without rest
wavelengths -- so every count has an independently stated
expected value.  The migration tests upgrade a database
frozen at the previous schema version and check that the
new tables arrive empty and usable, while the constraint
tests write directly to SQLite to prove the schema refuses
what the domain would never attempt: an unknown lamp type,
a feature without provenance, two active solutions for one
setup.  Domain validation is the friendly layer; these tests
verify the unfriendly layer underneath it.
"""

import sqlite3
from pathlib import Path

import pytest

from astrovault import instruments
from astrovault.arc_lamps import record_lamp_usage
from astrovault.health import health
from astrovault.lamp_lines import add_lamp_line, seed_reference_lines
from astrovault.metrics import metrics, spectroscopy_counts
from astrovault.metrics_prometheus import render_prometheus
from astrovault.schema import LATEST_VERSION
from astrovault.spectral_features import record_feature
from astrovault.store import Store
from astrovault.wavelength_solutions import activate_solution
from tests.conftest import ACTOR, store_at_latest, store_at_schema, table_names
from tests.spectroscopy_seed import make_lamp
from tests.test_wavelength_solutions import make_solution


def test_spectroscopy_counts(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    make_lamp(store, used_minutes=5400)  # exactly 90% of 100 hours
    make_lamp(store, "ne-1", lamp_type="Ne", status="spare", used_minutes=6001)
    record_lamp_usage(store, actor=ACTOR, code="thar-1", used_at="2027-03-01T19:00:00Z", minutes=1)
    seed_reference_lines(store, actor=ACTOR, lamp_type="He")
    add_lamp_line(
        store, actor=ACTOR, lamp_type="ThAr", wavelength_angstrom="4019.129", species="Th I"
    )
    make_solution(store, "ws-1")
    activate_solution(store, actor=ACTOR, code="ws-1")
    make_solution(store, "ws-2")
    record_feature(
        store,
        actor=ACTOR,
        kind="emission",
        target_code="m31",
        wavelength_angstrom="5050",
        rest_wavelength_angstrom="5000",
    )
    record_feature(
        store,
        actor=ACTOR,
        kind="absorption",
        target_code="hd1",
        wavelength_angstrom="5895.924",
    )
    counts = spectroscopy_counts(store)
    assert counts["arc_lamps"] == 2
    assert counts["installed_lamps"] == 1 and counts["spare_lamps"] == 1
    assert counts["failed_lamps"] == 0
    assert counts["lamps_near_lifetime"] == 2
    assert counts["lamps_over_lifetime"] == 1
    assert counts["lamp_usage_entries"] == 1
    assert counts["reference_lamp_lines"] == 25 and counts["custom_lamp_lines"] == 1
    assert counts["active_wavelength_solutions"] == 1
    assert counts["draft_wavelength_solutions"] == 1
    assert counts["superseded_wavelength_solutions"] == 0
    assert counts["spectral_features"] == 2
    assert counts["emission_features"] == 1 and counts["absorption_features"] == 1
    assert counts["features_with_redshift"] == 1
    payload = metrics(store)
    assert payload["spectroscopy"] == counts
    by_status = payload["by_status"]
    assert isinstance(by_status, dict)
    assert by_status["arc_lamp"] == {"installed": 1, "spare": 1}
    assert by_status["wavelength_solution"] == {"active": 1, "draft": 1}
    report = health(store)
    assert report["status"] == "ok" and report["schema_version"] == 27
    health_counts = report["counts"]
    assert isinstance(health_counts, dict)
    assert health_counts["arc_lamps"] == 2
    assert health_counts["wavelength_solutions"] == 2
    assert health_counts["spectral_features"] == 2
    assert report["spectroscopy"] == counts
    exposition = render_prometheus(store)
    assert "astrovault_spectroscopy_active_wavelength_solutions 1" in exposition
    assert "astrovault_spectroscopy_lamps_near_lifetime 2" in exposition
    assert 'astrovault_entity_records{entity="arc_lamp",status="installed"} 1' in exposition


def test_migration_23_upgrade_preserves_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "upgrade.db"
    with store_at_schema(path, monkeypatch, 22) as store:
        assert store.schema_version() == 22
        assert "arc_lamps" not in table_names(store)
        instruments.create_instrument(
            store, actor=ACTOR, code="spec-1", name="Spectrograph", kind="spectrograph"
        )
    with store_at_latest(path, monkeypatch) as store:
        assert store.schema_version() == LATEST_VERSION == 27
        tables = table_names(store)
        assert {
            "arc_lamps",
            "lamp_usage_log",
            "lamp_lines",
            "wavelength_solutions",
            "wave_solution_matches",
            "spectral_features",
        } <= tables
        assert store.fetch("instruments", "spec-1", "instrument")["kind"] == "spectrograph"
        lamp = make_lamp(store)
        assert lamp["code"] == "thar-1"


def test_migration_23_constraints(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    stamp = "2027-01-01T00:00:00Z"
    with pytest.raises(sqlite3.IntegrityError), store.transaction():
        store.conn.execute(
            "INSERT INTO arc_lamps (code, instrument_code, lamp_type, status,"
            " lifetime_hours, created_at, updated_at)"
            " VALUES ('bad-1', 'spec-1', 'thar', 'spare', 100, ?, ?)",
            (stamp, stamp),
        )
    with pytest.raises(sqlite3.IntegrityError), store.transaction():
        store.conn.execute(
            "INSERT INTO spectral_features (wavelength_milli_angstrom, kind,"
            " created_at, updated_at) VALUES (5000000, 'p-cygni', ?, ?)",
            (stamp, stamp),
        )
    # The partial unique index forbids two active solutions for
    # one instrument/configuration even under hand-written SQL.
    make_solution(store, "ws-1")
    make_solution(store, "ws-2")
    activate_solution(store, actor=ACTOR, code="ws-1")
    with pytest.raises(sqlite3.IntegrityError), store.transaction():
        store.conn.execute("UPDATE wavelength_solutions SET status = 'active' WHERE code = 'ws-2'")
