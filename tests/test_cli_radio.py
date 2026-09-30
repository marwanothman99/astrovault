"""CLI end to end: antenna/array/radio, migration 28, metrics.

The operator path declares three dishes in the 300/400/500 m
triangle, arrays them, reads baselines and uv coverage, books
a radio observation, runs the calculators, records RFI, and
watches the overlap check exit partial until mitigation. The
migration test upgrades a schema-27 database with real rows
before exercising the radio tables.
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
from tests.conftest import json_cmd, run_cmd, store_at_latest, store_at_schema, table_names
from tests.test_radio_observations import seed_observation


def cli_ok(db: Path, command: str) -> None:
    assert run_cmd(db, command) == 0, command


def json_ok(db: Path, capsys: pytest.CaptureFixture[str], command: str) -> dict:
    code, payload = json_cmd(db, capsys, command)
    assert code == 0, command
    return payload


def test_cli_radio_flow(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cli_ok(db, "antenna create ant-a --site cerro-alto --name A --mount alt-az --diameter-m 25")
    cli_ok(
        db,
        "antenna create ant-b --site cerro-alto --name B --mount alt-az "
        "--diameter-m 25 --east-m 300",
    )
    cli_ok(
        db,
        "antenna create ant-c --site cerro-alto --name C --mount equatorial "
        "--diameter-milli-m 12000 --north-m 400",
    )
    payload = json_ok(db, capsys, "antenna list --site cerro-alto --mount alt-az")
    assert payload["total"] == 2
    cli_ok(db, "array create array-1 --name Compact")
    for code in ("ant-a", "ant-b", "ant-c"):
        cli_ok(db, f"array add-antenna array-1 --antenna {code}")
    payload = json_ok(db, capsys, "array show array-1")
    assert payload["baseline_count"] == 3 and payload["max_baseline_m"] == "500"
    payload = json_ok(db, capsys, "array baselines array-1")
    assert payload["total"] == 3 and payload["rows"][2]["length_m"] == "500"
    payload = json_ok(db, capsys, "array members array-1")
    assert payload["total"] == 3
    payload = json_ok(
        db,
        capsys,
        "array uv-coverage array-1 --declination-deg 0 --frequency-mhz 1420.406 "
        "--latitude-deg 0 --grid-size 4",
    )
    assert payload["mode"] == "snapshot" and payload["filling_factor_bps"] == 3750
    payload = json_ok(
        db,
        capsys,
        "array uv-coverage array-1 --declination-deg -30.2 --frequency-mhz 1420.406 "
        "--ha-start-hours -2 --ha-end-hours 2 --ha-step-hours 0.5",
    )
    assert payload["mode"] == "synthesis" and payload["ha_samples"] == 9
    cli_ok(db, "antenna status ant-c maintenance")
    cli_ok(db, "antenna status ant-b maintenance")
    code, payload = json_cmd(
        db,
        capsys,
        "array uv-coverage array-1 --declination-deg 0 --frequency-mhz 1420.406",
    )
    assert code == 1 and payload["ok"] is False
    cli_ok(db, "antenna status ant-b operational")
    cli_ok(db, "antenna status ant-c operational")
    cli_ok(db, "array remove-antenna array-1 --antenna ant-c")
    cli_ok(db, "array add-antenna array-1 --antenna ant-c")
    cli_ok(db, "antenna update ant-a --notes reference")
    cli_ok(db, "array update array-1 --name Compact-Array")


def test_cli_radio_observation_and_rfi(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cli_ok(db, "antenna create ant-a --site cerro-alto --name A --mount alt-az --diameter-m 25")
    cli_ok(
        db,
        "antenna create ant-b --site cerro-alto --name B --mount alt-az "
        "--diameter-m 25 --east-m 300",
    )
    cli_ok(db, "array create array-1 --name Compact")
    cli_ok(db, "array add-antenna array-1 --antenna ant-a")
    cli_ok(db, "array add-antenna array-1 --antenna ant-b")
    cli_ok(
        db,
        "radio create obs-1 --array array-1 --target m31 --frequency-mhz 1420.406 "
        "--bandwidth-mhz 100 --sefd-jy 100 --integration-minutes 60 "
        "--starts-at 2027-03-01T20:00:00Z --ends-at 2027-03-01T22:00:00Z --run run-1",
    )
    payload = json_ok(db, capsys, "radio show obs-1")
    assert payload["rms_micro_jy"] == 118 and payload["run_code"] == "run-1"
    payload = json_ok(db, capsys, "radio list --array array-1")
    assert payload["total"] == 1
    cli_ok(db, "radio status obs-1 observing")
    cli_ok(db, "radio update obs-1 --notes on-source")
    payload = json_ok(
        db,
        capsys,
        "radio sensitivity --sefd-jy 100 --bandwidth-mhz 100 "
        "--integration-minutes 60 --target-rms-micro-jy 100",
    )
    assert payload["rms_micro_jy"] == 118
    assert payload["required_integration_seconds"] == "5000"
    payload = json_ok(
        db,
        capsys,
        "radio line --rest-frequency-mhz 1500 --observed-frequency-mhz 1000 "
        "--channel-width-mhz 1",
    )
    assert payload["redshift"] == "0.5"
    payload = json_ok(
        db,
        capsys,
        "radio rfi-record --site cerro-alto --starts-at 2027-03-01T21:00:00Z "
        "--ends-at 2027-03-01T21:30:00Z --frequency-min-mhz 1400 "
        "--frequency-max-mhz 1450 --strength-db 12.5 --source satellite",
    )
    event_id = payload["id"]
    payload = json_ok(db, capsys, f"radio rfi-show {event_id}")
    assert payload["strength_db"] == "12.5"
    payload = json_ok(db, capsys, "radio rfi-list --status open")
    assert payload["total"] == 1
    code, payload = json_cmd(db, capsys, "radio rfi-check")
    assert code == 1 and payload["flagged_observations"] == 1
    cli_ok(db, f"radio rfi-mitigate {event_id}")
    payload = json_ok(db, capsys, "radio rfi-check")
    assert payload["ok"] is True
    cli_ok(db, f"radio rfi-reopen {event_id}")
    code, _payload = json_cmd(db, capsys, "radio rfi-check --observation obs-1")
    assert code == 1
    payload = json_ok(db, capsys, "health")
    assert payload["schema_version"] == LATEST_VERSION == 28
    assert payload["counts"]["antennas"] == 2
    assert payload["counts"]["rfi_events"] == 1


def test_metrics_health_prometheus_radio_counts(radio_store: Store) -> None:
    assert summary_counts(radio_store)["radio"]["antennas"] == 0  # type: ignore[index]
    seed_observation(radio_store)
    counts = summary_counts(radio_store)["radio"]
    assert isinstance(counts, dict)
    assert counts["antennas"] == 3 and counts["operational_antennas"] == 3
    assert counts["antenna_arrays"] == 1 and counts["array_antennas"] == 3
    assert counts["radio_observations"] == 1
    assert counts["scheduled_radio_observations"] == 1
    assert counts["rfi_events"] == 0 and counts["open_rfi_events"] == 0
    entities = health_report(radio_store)["counts"]
    assert isinstance(entities, dict)
    assert entities["antenna_arrays"] == 1 and entities["radio_observations"] == 1
    text = render_prometheus(radio_store)
    assert "astrovault_radio_antennas 3" in text
    assert "astrovault_radio_scheduled_radio_observations 1" in text


def test_migration_28_upgrade(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "legacy.db"
    with store_at_schema(path, monkeypatch, 27) as old:
        assert "antennas" not in table_names(old)
        sites.create_site(
            old,
            actor="ops",
            code="cerro-alto",
            name="Cerro Alto",
            latitude_deg=-30.2,
            longitude_deg=-70.7,
            elevation_m=2200,
        )
    with store_at_latest(path, monkeypatch) as upgraded:
        assert upgraded.schema_version() == 28
        names = table_names(upgraded)
        assert {
            "antennas",
            "antenna_arrays",
            "array_antennas",
            "radio_observations",
            "rfi_events",
        } <= names
        assert sites.get_site(upgraded, "cerro-alto")["name"] == "Cerro Alto"
        seed_observation(upgraded)
