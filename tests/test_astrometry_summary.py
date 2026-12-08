"""Astrometry in metrics, health, Prometheus, and migration 25 upgrade."""

from __future__ import annotations

from pathlib import Path

from astrovault.health import health
from astrovault.metrics import metrics
from astrovault.metrics_counts_astrometry import astrometry_counts
from astrovault.metrics_prometheus import render_prometheus
from astrovault.schema import LATEST_VERSION
from astrovault.store import Store
from tests.astrometry_seed import make_measurement, make_solution, seed_astrometry
from tests.conftest import store_at_latest, store_at_schema, table_names


def _seeded(store: Store) -> None:
    make_solution(store, "sol-1", status="active")
    make_solution(store, "sol-2")
    make_measurement(store, epoch="2020")
    make_measurement(store, epoch="2021", quality="suspect")
    make_measurement(store, epoch="2022", quality="rejected")


def test_astrometry_counts(astrometry_store: Store) -> None:
    _seeded(astrometry_store)
    counts = astrometry_counts(astrometry_store)
    assert counts["astrometric_solutions"] == 2
    assert counts["active_astrometric_solutions"] == 1
    assert counts["draft_astrometric_solutions"] == 1
    assert counts["superseded_astrometric_solutions"] == 0
    assert counts["position_measurements"] == 3
    assert counts["good_position_measurements"] == 1
    assert counts["suspect_position_measurements"] == 1
    assert counts["rejected_position_measurements"] == 1
    assert counts["measured_targets"] == 1


def test_metrics_health_prometheus_carry_astrometry(astrometry_store: Store) -> None:
    _seeded(astrometry_store)
    payload = metrics(astrometry_store)
    astrometry = payload["astrometry"]
    assert isinstance(astrometry, dict) and astrometry["position_measurements"] == 3
    by_status = payload["by_status"]
    assert isinstance(by_status, dict)
    assert by_status["astrometric_solution"] == {"active": 1, "draft": 1}
    report = health(astrometry_store)
    assert report["status"] == "ok" and report["schema_version"] == 30
    counts = report["counts"]
    assert isinstance(counts, dict)
    assert counts["astrometric_solutions"] == 2
    assert counts["position_measurements"] == 3
    exposition = render_prometheus(astrometry_store)
    assert "astrovault_astrometry_position_measurements" in exposition
    assert 'entity="astrometric_solution"' in exposition
    assert "astrovault_schema_version 30" in exposition


def test_migration_25_upgrade_preserves_data(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "upgrade.db"
    with store_at_schema(path, monkeypatch, 24) as old:
        assert old.schema_version() == 24
        assert "astrometric_solutions" not in table_names(old)
        seed_astrometry(old)
    with store_at_latest(path, monkeypatch) as upgraded:
        assert upgraded.schema_version() == LATEST_VERSION == 30
        names = table_names(upgraded)
        assert {"astrometric_solutions", "position_measurements"} <= names
        assert upgraded.exists("targets", "pm-1")
        assert astrometry_counts(upgraded)["position_measurements"] == 0
        make_solution(upgraded, status="active")
        make_measurement(upgraded, solution_code="sol-1")
        assert astrometry_counts(upgraded)["active_astrometric_solutions"] == 1
