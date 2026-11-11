"""CLI end to end: ao/guide-star/laser, migration 29, metrics.

The operator path declares an AO system on the seeded telescope,
records performance, opens a session on a laser guide star, checks
the budget comparison exit partial while over, walks the laser
safety gate from blocked to propagated, and reads health/metrics.
The migration test upgrades a schema-28 database with real rows
before exercising the AO tables.

End-to-end tests drive the real argument parser and JSON output,
including exit codes: partial answers exit 1, refusals exit 2, and
success exits 0. The migration test builds a version-28 database
with a live site row before upgrading, because an upgrade that only
works on an empty database is not an upgrade path.

Command-reference regeneration is part of the round, and the docs
tests fail if the generated file drifts from the parser, so a new
command cannot ship undocumented by forgetting the regeneration
step. Partial-exit commands are declared in the generator, keeping
the reference honest about which commands exit 1 on a successful
but unfavourable answer.

Exit-code assertions accompany the payload assertions, because a
script driving the CLI branches on the code first and reads the
payload second; both are contract.

Migration tests upgrade a populated database, not an empty one.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from astrovault import sites
from astrovault.health import health as health_report
from astrovault.metrics import summary_counts
from astrovault.metrics_prometheus import render_prometheus
from astrovault.schema import LATEST_VERSION
from astrovault.store import Store
from tests.conftest import (
    json_cmd,
    make_instrument,
    make_site,
    make_target,
    make_telescope,
    run_cmd,
    store_at_latest,
    store_at_schema,
    table_names,
)
from tests.test_ao_systems import make_ao_system, make_performance, seed_ao
from tests.test_cli_microlensing import cli_ok, json_ok
from tests.test_guide_stars import make_laser, make_natural


def _declare(db: Path) -> None:
    cli_ok(
        db,
        "ao create ao-1 --telescope tel-1 --instrument cam-1 --name AO-One "
        "--actuators 1000 --wfs-kind shack-hartmann --loop-rate-hz 500",
    )
    cli_ok(db, "guide-star create ngs-1 --kind natural --name Guide --target m31 --magnitude 8.25")
    cli_ok(
        db,
        "guide-star create lgs-1 --kind laser --name Sodium --system ao-1 --power-w 22.5",
    )


def test_cli_ao_flow(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _declare(db)
    payload = json_ok(db, capsys, "ao show ao-1")
    assert payload["actuators"] == 1000 and payload["instrument_code"] == "cam-1"
    payload = json_ok(db, capsys, "ao list --wfs-kind shack-hartmann")
    assert payload["total"] == 1
    cli_ok(db, "ao update ao-1 --loop-rate-hz 1000")
    payload = json_ok(
        db,
        capsys,
        "ao performance-record --system ao-1 --recorded-at 2027-03-01T21:00:00Z "
        "--strehl-percent 60 --residual-rms-nm 150 --seeing-arcsec 0.8 "
        "--guide-star-magnitude 12.5 --loop-closed --wavelength-nm 1650",
    )
    assert payload["strehl_bps"] == 6000 and payload["predicted_strehl_bps"] == 7216
    performance_id = payload["id"]
    payload = json_ok(db, capsys, f"ao performance-show {performance_id}")
    assert payload["loop_closed"] is True
    payload = json_ok(db, capsys, "ao performance-list --system ao-1")
    assert payload["total"] == 1
    payload = json_ok(db, capsys, "ao summary ao-1")
    assert payload["site_code"] == "cerro-alto"
    assert payload["performance"]["mean_strehl_bps"] == 6000
    payload = json_ok(db, capsys, "ao predict --residual-rms-nm 100 --wavelength-nm 1000")
    assert payload["predicted_strehl_bps"] == 6738
    payload = json_ok(
        db, capsys, "ao required-residual --wavelength-nm 1650 --target-strehl-percent 50"
    )
    assert payload["required_residual_rms_nm"] == 218
    payload = json_ok(
        db,
        capsys,
        "ao fitting --reference-fitting-nm 200 --reference-actuators 100 --actuators 400",
    )
    assert payload["fitting_nm"] == 112


def test_cli_ao_session_and_budget(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _declare(db)
    cli_ok(
        db,
        "ao performance-record --system ao-1 --recorded-at 2027-03-01T21:00:00Z "
        "--strehl-bps 6000 --residual-rms-nm 150 --seeing-milli-arcsec 800 "
        "--guide-star-magnitude-milli 12500 --loop-closed",
    )
    payload = json_ok(
        db,
        capsys,
        "ao session-create sess-1 --system ao-1 --starts-at 2027-03-01T20:30:00Z "
        "--guide-star lgs-1 --guide-star-kind laser --run run-1",
    )
    assert payload["status"] == "open"
    payload = json_ok(db, capsys, "ao session-end sess-1 --ends-at 2027-03-01T23:30:00Z")
    assert payload["aggregate"]["mean_strehl_bps"] == 6000
    payload = json_ok(db, capsys, "ao session-show sess-1")
    assert payload["aggregate"]["loop_closure_bps"] == 10000
    payload = json_ok(db, capsys, "ao session-list --system ao-1")
    assert payload["total"] == 1
    cli_ok(
        db,
        "ao session-create sess-2 --system ao-1 --starts-at 2027-03-02T20:30:00Z",
    )
    cli_ok(db, "ao session-cancel sess-2")
    cli_ok(
        db,
        "ao budget-create budget-1 --system ao-1 --name Design --fitting-nm 30 "
        "--temporal-nm 40 --measurement-nm 0 --aliasing-nm 0 --anisoplanatism-nm 0",
    )
    payload = json_ok(db, capsys, "ao budget-show budget-1")
    assert payload["total_rss_nm"] == 50 and payload["dominant_term"] == "temporal"
    payload = json_ok(db, capsys, "ao budget-list --system ao-1")
    assert payload["total"] == 1
    code, payload = json_cmd(db, capsys, "ao budget-compare budget-1 --measured-nm 60")
    assert code == 1 and payload["ok"] is False and payload["over_by_nm"] == 10
    code, payload = json_cmd(db, capsys, "ao budget-compare budget-1")
    assert code == 1 and payload["measured_residual_nm"] == 150
    cli_ok(db, "ao budget-update budget-1 --measurement-nm 200")
    payload = json_ok(db, capsys, "ao budget-compare budget-1")
    assert payload["ok"] is True
    cli_ok(db, "ao budget-status budget-1 superseded")
    cli_ok(db, "ao status ao-1 maintenance")
    cli_ok(db, "ao status ao-1 operational")


def test_cli_guide_star_and_laser(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _declare(db)
    payload = json_ok(db, capsys, "guide-star show lgs-1")
    assert payload["wavelength_nm"] == 589 and payload["shutter_state"] == "closed"
    payload = json_ok(db, capsys, "guide-star list --kind laser")
    assert payload["total"] == 1
    cli_ok(db, "guide-star update lgs-1 --power-w 25")
    cli_ok(db, "guide-star status ngs-1 maintenance")
    cli_ok(db, "guide-star status ngs-1 operational")
    code, payload = json_cmd(
        db,
        capsys,
        "laser check --guide-star lgs-1 --starts-at 2027-03-01T21:00:00Z "
        "--ends-at 2027-03-01T22:30:00Z",
    )
    assert code == 1 and payload["ok"] is False
    assert payload["blockers"][0]["code"] == "laser_shutter_closed"
    cli_ok(db, "laser shutter-open --guide-star lgs-1 --at 2027-03-01T20:55:00Z")
    payload = json_ok(db, capsys, "laser shutter-events --guide-star lgs-1")
    assert payload["total"] == 1
    payload = json_ok(
        db,
        capsys,
        "laser avoidance-create --site cerro-alto --starts-at 2027-03-01T23:00:00Z "
        "--ends-at 2027-03-01T23:30:00Z --reason overflight",
    )
    window_id = payload["id"]
    payload = json_ok(db, capsys, f"laser avoidance-show {window_id}")
    assert payload["status"] == "active"
    payload = json_ok(db, capsys, "laser avoidance-list --site cerro-alto")
    assert payload["total"] == 1
    cli_ok(db, f"laser avoidance-cancel {window_id}")
    payload = json_ok(
        db,
        capsys,
        "laser propagation-create --guide-star lgs-1 "
        "--starts-at 2027-03-01T21:00:00Z --ends-at 2027-03-01T22:30:00Z",
    )
    propagation_id = payload["id"]
    assert payload["minutes"] == 90 and payload["status"] == "planned"
    payload = json_ok(db, capsys, f"laser propagation-show {propagation_id}")
    assert payload["requested_by"] == "ops"
    payload = json_ok(db, capsys, "laser propagation-list --guide-star lgs-1")
    assert payload["total"] == 1
    # The requester cannot approve; a second actor can.
    assert run_cmd(db, f"laser propagation-approve {propagation_id}") == 1
    assert run_cmd(db, f"laser propagation-approve {propagation_id}", actor="safety-officer") == 0
    payload = json_ok(db, capsys, f"laser propagate {propagation_id}")
    assert payload["status"] == "completed" and payload["propagation_minutes_total"] == 90
    payload = json_ok(db, capsys, "laser log")
    assert payload["total_minutes"] == 90 and payload["total_sessions"] == 1
    cli_ok(db, "laser shutter-close --guide-star lgs-1 --at 2027-03-01T23:00:00Z")
    payload = json_ok(
        db,
        capsys,
        "laser propagation-create --guide-star lgs-1 "
        "--starts-at 2027-03-02T21:00:00Z --ends-at 2027-03-02T22:00:00Z",
    )
    cli_ok(db, f"laser propagation-cancel {payload['id']}")
    payload = json_ok(db, capsys, "health")
    assert payload["schema_version"] == LATEST_VERSION == 29
    assert payload["counts"]["ao_systems"] == 1
    assert payload["counts"]["laser_propagations"] == 2


def test_metrics_health_prometheus_ao_counts(store: Store) -> None:
    assert summary_counts(store)["ao"]["ao_systems"] == 0  # type: ignore[index]
    seed_ao(store)
    make_target(store)
    make_natural(store)
    make_laser(store)
    make_performance(store)
    counts = summary_counts(store)["ao"]
    assert isinstance(counts, dict)
    assert counts["ao_systems"] == 1 and counts["operational_ao_systems"] == 1
    assert counts["guide_stars"] == 2 and counts["laser_guide_stars"] == 1
    assert counts["ao_performance_rows"] == 1
    assert counts["laser_propagation_minutes"] == 0
    entities = health_report(store)["counts"]
    assert isinstance(entities, dict)
    assert entities["ao_systems"] == 1 and entities["guide_stars"] == 2
    text = render_prometheus(store)
    assert "astrovault_ao_ao_systems 1" in text
    assert "astrovault_ao_laser_guide_stars 1" in text


def test_migration_29_upgrade(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "legacy.db"
    with store_at_schema(path, monkeypatch, 28) as old:
        assert "ao_systems" not in table_names(old)
        make_site(old)
    with store_at_latest(path, monkeypatch) as upgraded:
        assert upgraded.schema_version() == 29
        names = table_names(upgraded)
        assert {
            "ao_systems",
            "ao_performance",
            "guide_stars",
            "laser_shutters",
            "aircraft_avoidance_windows",
            "laser_propagations",
            "ao_sessions",
            "ao_error_budgets",
        } <= names
        assert sites.get_site(upgraded, "cerro-alto")["name"] == "Cerro Alto"
        make_telescope(upgraded)
        make_instrument(upgraded)
        from astrovault import instruments

        instruments.mount_instrument(upgraded, actor="ops", code="cam-1", telescope_code="tel-1")
        make_ao_system(upgraded, instrument_code="cam-1")
