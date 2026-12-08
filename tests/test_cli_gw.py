"""CLI end to end: gw/skymap/counterpart, migration 30, metrics.

The operator path declares an event, tiles its sky map, reads the
credible regions, plans pointings, declares and vets a counterpart
candidate, and runs a campaign over the seeded run. Partial
answers exit 1, refusals exit 2, success exits 0. The migration
test upgrades a populated schema-29 database before exercising
the new tables.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from astrovault import sites
from astrovault.schema import LATEST_VERSION
from tests.conftest import (
    json_cmd,
    make_site,
    run_cmd,
    store_at_latest,
    store_at_schema,
    table_names,
)
from tests.test_cli_microlensing import cli_ok, json_ok
from tests.test_gw_events import make_gw_event

EVENT_CMD = (
    "gw create gw-1 --external-id S270301a --detected-at 2027-03-01T19:00:00Z "
    "--false-alarm-rate-per-year 0.01 --network-snr 12.5 --distance-mpc 40 "
    "--distance-uncertainty-mpc 8 --prob-bns-percent 90 --prob-terrestrial-percent 5 "
    "--has-remnant-percent 80 --localisation-area-sq-deg 120.5"
)


def _declare_tiles(db: Path) -> None:
    cli_ok(
        db,
        "skymap create tile-a --event gw-1 --ra-deg 180 --dec-deg=-20 "
        "--radius-deg 1 --probability-percent 30",
    )
    cli_ok(
        db,
        "skymap create tile-b --event gw-1 --ra-deg 182 --dec-deg=-20 "
        "--radius-deg 2 --probability-percent 40",
    )
    cli_ok(
        db,
        "skymap create tile-c --event gw-1 --ra-deg 190 --dec-deg=-20 "
        "--radius-deg 1 --probability-percent 20",
    )


def test_cli_gw_event_and_skymap(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cli_ok(db, EVENT_CMD)
    payload = json_ok(db, capsys, "gw show gw-1")
    assert payload["dominant_classification"] == "bns"
    assert payload["unclassified_bps"] == 500
    payload = json_ok(db, capsys, "gw list --status candidate")
    assert payload["total"] == 1
    cli_ok(db, "gw update gw-1 --prob-bns-percent 85")
    assert run_cmd(db, "gw update gw-1 --prob-bbh-percent 11") == 2
    _declare_tiles(db)
    payload = json_ok(db, capsys, "skymap show tile-a")
    assert payload["probability_bps"] == 3000
    payload = json_ok(db, capsys, "skymap list --event gw-1")
    assert payload["total"] == 3
    payload = json_ok(db, capsys, "skymap coverage --event gw-1")
    assert payload["credible_50"]["tile_codes"] == ["tile-b", "tile-a"]
    assert payload["credible_90"]["tiles_needed"] == 3
    assert payload["ok"] is True
    payload = json_ok(
        db,
        capsys,
        "skymap plan --event gw-1 --telescope tel-1 --at 2027-03-02T05:00:00Z "
        "--fov-radius-deg 3",
    )
    assert [block["tile_code"] for block in payload["blocks"]] == ["tile-a", "tile-c"]
    assert payload["covered_probability_bps"] == 9000
    code, payload = json_cmd(
        db,
        capsys,
        "skymap plan --event gw-1 --telescope tel-1 --at 2027-03-02T17:00:00Z "
        "--fov-radius-deg 3",
    )
    assert code == 1 and payload["ok"] is False and payload["dark"] is False
    cli_ok(db, "skymap status tile-c superseded")
    code, payload = json_cmd(db, capsys, "skymap coverage --event gw-1")
    assert code == 1 and payload["ok"] is False
    cli_ok(db, "skymap status tile-c active")
    cli_ok(db, "gw status gw-1 confirmed")
    payload = json_ok(db, capsys, "gw summary gw-1")
    assert payload["active_tiles"] == 3
    assert payload["tile_probability_bps"] == 9000


def test_cli_counterpart_and_campaign(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    cli_ok(db, EVENT_CMD)
    _declare_tiles(db)
    cli_ok(
        db,
        "transient create tr-1 --source gravitational-wave "
        "--discovered-at 2027-03-01T21:00:00Z --ra-deg 180 --dec-deg=-20 "
        "--magnitude 18.5 --uncertainty-arcmin 5 --classification kilonova",
    )
    payload = json_ok(
        db,
        capsys,
        "counterpart create cp-1 --event gw-1 --transient tr-1 "
        "--detected-at 2027-03-01T21:00:00Z --offset-arcmin 20 --magnitude 18.5 "
        "--host-galaxy NGC4993 --host-distance-mpc 42 --fading-mag-per-day 0.6",
    )
    assert payload["vetting_score"] == 900
    payload = json_ok(db, capsys, "counterpart vet cp-1")
    assert payload["ok"] is True and payload["coincident_time"] is True
    payload = json_ok(db, capsys, "counterpart list --event gw-1")
    assert payload["total"] == 1
    cli_ok(db, "counterpart status cp-1 confirmed")
    cli_ok(db, "gw campaign-create camp-1 --event gw-1 --name Response")
    cli_ok(db, "gw campaign-assign camp-1 --telescope tel-1")
    payload = json_ok(db, capsys, "gw campaign-telescopes camp-1")
    assert payload["total"] == 1
    cli_ok(db, "gw campaign-link-run camp-1 --run run-1 --tile tile-a")
    payload = json_ok(db, capsys, "gw campaign-runs camp-1")
    assert payload["total"] == 1
    code, payload = json_cmd(db, capsys, "gw campaign-coverage camp-1")
    # run-1 is scheduled, not completed: nothing covered yet.
    assert code == 1 and payload["covered_probability_bps"] == 0
    assert payload["scheduled_latency_minutes"] == 60
    cli_ok(db, "run start run-1")
    cli_ok(db, "run complete run-1")
    code, payload = json_cmd(db, capsys, "gw campaign-coverage camp-1")
    assert code == 1 and payload["covered_probability_bps"] == 3000
    assert payload["latency_minutes"] == 60
    cli_ok(db, "gw campaign-update camp-1 --target-probability-percent 30")
    payload = json_ok(db, capsys, "gw campaign-coverage camp-1")
    assert payload["ok"] is True
    payload = json_ok(db, capsys, "health")
    assert payload["schema_version"] == LATEST_VERSION == 30
    assert payload["counts"]["gw_events"] == 1
    assert payload["counts"]["counterpart_candidates"] == 1


def test_migration_30_upgrade(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "legacy.db"
    with store_at_schema(path, monkeypatch, 29) as old:
        assert "gw_events" not in table_names(old)
        make_site(old)
    with store_at_latest(path, monkeypatch) as upgraded:
        assert upgraded.schema_version() == 30
        names = table_names(upgraded)
        assert {
            "gw_events",
            "skymap_tiles",
            "counterpart_candidates",
            "gw_campaigns",
            "gw_campaign_telescopes",
            "gw_campaign_observations",
        } <= names
        assert sites.get_site(upgraded, "cerro-alto")["name"] == "Cerro Alto"
        make_gw_event(upgraded)
