"""Photometry in metrics, health, Prometheus, and migration 24 upgrade."""

from __future__ import annotations

from pathlib import Path

from astrovault import comp_stars, eclipse_events, standard_stars
from astrovault.health import health
from astrovault.metrics import metrics
from astrovault.metrics_counts_photometry import photometry_counts
from astrovault.metrics_prometheus import render_prometheus
from astrovault.schema import LATEST_VERSION
from astrovault.store import Store
from tests.conftest import ACTOR, store_at_latest, store_at_schema, table_names
from tests.photometry_seed import make_point, seed_photometry


def _seeded(store: Store) -> None:
    make_point(store)
    make_point(store, observed_at="2027-03-01T02:00:00Z", quality="suspect")
    make_point(store, observed_at="2027-03-01T03:00:00Z", quality="rejected")
    comp_stars.add_comp_star(
        store,
        actor=ACTOR,
        target_code="var-1",
        comp_target_code="comp-1",
        filter_name="V",
        known_magnitude="10.000",
    )
    standard_stars.create_standard(
        store, actor=ACTOR, code="std-a", target_code="std-1", status="active"
    )
    standard_stars.add_magnitude(
        store, actor=ACTOR, standard_code="std-a", filter_name="V", magnitude="9.000"
    )
    eclipse_events.record_eclipse(
        store, actor=ACTOR, target_code="var-1", observed_at="2027-03-01T00:00:00Z"
    )


def test_photometry_counts(photometry_store: Store) -> None:
    _seeded(photometry_store)
    counts = photometry_counts(photometry_store)
    assert counts["photometry_points"] == 3
    assert counts["good_photometry_points"] == 1
    assert counts["suspect_photometry_points"] == 1
    assert counts["rejected_photometry_points"] == 1
    assert counts["comp_stars"] == 1 and counts["active_standard_stars"] == 1
    assert counts["standard_star_magnitudes"] == 1 and counts["eclipse_events"] == 1


def test_metrics_health_prometheus_carry_photometry(photometry_store: Store) -> None:
    _seeded(photometry_store)
    payload = metrics(photometry_store)
    photometry = payload["photometry"]
    assert isinstance(photometry, dict) and photometry["photometry_points"] == 3
    by_status = payload["by_status"]
    assert isinstance(by_status, dict) and by_status["standard_star"] == {"active": 1}
    report = health(photometry_store)
    assert report["status"] == "ok" and report["schema_version"] == 24
    counts = report["counts"]
    assert isinstance(counts, dict)
    assert counts["photometry_points"] == 3 and counts["standard_stars"] == 1
    assert counts["eclipse_events"] == 1
    exposition = render_prometheus(photometry_store)
    assert "astrovault_photometry_photometry_points" in exposition
    assert 'entity="standard_star"' in exposition


def test_migration_24_upgrade_preserves_data(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "upgrade.db"
    with store_at_schema(path, monkeypatch, 23) as old:
        assert old.schema_version() == 23
        assert "photometry_points" not in table_names(old)
        seed_photometry(old)
    with store_at_latest(path, monkeypatch) as upgraded:
        assert upgraded.schema_version() == LATEST_VERSION == 24
        names = table_names(upgraded)
        assert {
            "photometry_points",
            "comp_stars",
            "standard_stars",
            "standard_star_magnitudes",
            "eclipse_events",
        } <= names
        # Pre-upgrade registry rows survive; photometry starts empty.
        assert upgraded.exists("targets", "var-1")
        assert photometry_counts(upgraded)["photometry_points"] == 0
        make_point(upgraded)
        assert photometry_counts(upgraded)["photometry_points"] == 1
