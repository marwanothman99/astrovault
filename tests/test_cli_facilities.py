"""CLI end-to-end for facilities: exit codes are the contract.

Partial answers (power load, cooling deviation, network SLA, facility
readiness/report) exit 1 with the full JSON payload; gated enclosure
opens exit 1 with a typed error; validation exits 2.
"""

from pathlib import Path

import pytest

from tests.conftest import SITE_CMD, TELESCOPE_CMD, json_cmd, run_cmd, run_json


def seed_facility_cli(db: Path) -> None:
    commands = (
        SITE_CMD,
        TELESCOPE_CMD,
        "enclosure create dome-1 --site cerro-alto --telescope tel-1 "
        "--kind dome --slew-rate-milli-deg-per-sec 1000",
        "conditions add --site cerro-alto --recorded-at 2027-03-01T19:00:00Z "
        "--temperature-c 8.5 --humidity 40 --wind-speed-ms 6.2 "
        "--wind-direction 270 --pressure-hpa 780.4",
        "power create grid-1 --site cerro-alto --kind grid --capacity-watts 3000",
        "power reading --system grid-1 --recorded-at 2027-03-01T20:00:00Z "
        "--load-watts 2000 --voltage-tenths 2300 --frequency-milli-hz 50000",
        "cooling create hvac-1 --site cerro-alto --kind hvac --setpoint-c 18.0",
        "cooling reading --system hvac-1 --recorded-at 2027-03-01T20:00:00Z "
        "--temperature-c 18.5",
        "network create link-1 --site cerro-alto --provider AndesNet " "--bandwidth-mbps 1000",
        "network check --link link-1 --checked-at 2027-03-01T20:00:00Z "
        "--result ok --latency-milli-ms 12000 --packet-loss-bps 0 "
        "--throughput-mbps 900",
        "enclosure close dome-1 --at 2027-03-01T19:30:00Z",
    )
    for command in commands:
        assert run_cmd(db, command) == 0, command


def test_facility_cli_flow(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_facility_cli(blank_db)
    capsys.readouterr()
    shown = run_json(blank_db, capsys, "enclosure show dome-1")
    assert shown["shutter_state"] == "closed"
    code, opened = json_cmd(
        blank_db,
        capsys,
        "enclosure open dome-1 --at 2027-03-01T20:00:00Z --azimuth-milli-deg 180000",
    )
    assert code == 0 and opened["shutter_state"] == "open"
    code, rotated = json_cmd(
        blank_db,
        capsys,
        "enclosure rotate dome-1 --at 2027-03-01T20:05:00Z --azimuth-milli-deg 190000",
    )
    assert code == 0 and rotated["estimated_slew_seconds"] == 10
    events = run_json(blank_db, capsys, "enclosure events --enclosure dome-1")
    assert events["total"] == 3
    load = run_json(blank_db, capsys, "power load --site cerro-alto")
    assert load["ok"] is True and load["records"][0]["load_bps"] == 6666
    deviation = run_json(blank_db, capsys, "cooling deviation")
    assert deviation["ok"] is True
    sla = run_json(blank_db, capsys, "network sla")
    assert sla["records"][0]["availability_bps"] == 10000
    transfer = run_json(blank_db, capsys, "network transfer --link link-1 --bytes 900000000")
    assert transfer["estimated_seconds"] == 9  # 7.2e9 / (900e6 * 0.9) = 8.88 -> 9
    assert transfer["throughput_source"] == "latest_ok_check"
    readiness = run_json(
        blank_db, capsys, "facility readiness --site cerro-alto --at 2027-03-01T20:10:00Z"
    )
    assert readiness["ready"] is True
    report = run_json(blank_db, capsys, "facility report --at 2027-03-01T20:10:00Z")
    assert report["ok"] is True and report["ready_sites"] == 1
    metrics = run_json(blank_db, capsys, "metrics")
    assert metrics["facilities"]["open_enclosures"] == 1
    assert metrics["totals"]["enclosure"] == 1


def test_facility_cli_partial_exits(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_facility_cli(blank_db)
    capsys.readouterr()
    # Overload, out-of-band cooling, and a failed check flip each report.
    assert (
        run_cmd(
            blank_db,
            "power reading --system grid-1 --recorded-at 2027-03-01T21:00:00Z "
            "--load-watts 3300 --voltage-tenths 2300 --frequency-milli-hz 50000",
        )
        == 0
    )
    code, load = json_cmd(blank_db, capsys, "power load")
    assert code == 1 and load["overloaded_systems"] == ["grid-1"]
    assert (
        run_cmd(
            blank_db,
            "cooling reading --system hvac-1 --recorded-at 2027-03-01T21:00:00Z "
            "--temperature-c 21.0",
        )
        == 0
    )
    code, deviation = json_cmd(blank_db, capsys, "cooling deviation")
    assert code == 1 and deviation["out_of_band_readings"] == 1
    assert (
        run_cmd(
            blank_db,
            "network check --link link-1 --checked-at 2027-03-01T21:00:00Z "
            "--result failed --latency-milli-ms 0 --packet-loss-bps 10000 "
            "--throughput-mbps 0",
        )
        == 0
    )
    code, sla = json_cmd(blank_db, capsys, "network sla")
    assert code == 1 and sla["records"][0]["availability_bps"] == 5000
    code, readiness = json_cmd(
        blank_db, capsys, "facility readiness --site cerro-alto --at 2027-03-01T21:10:00Z"
    )
    assert code == 1 and readiness["ready"] is False
    assert "power_overloaded:grid-1" in readiness["reasons"]
    code, report = json_cmd(blank_db, capsys, "facility report --at 2027-03-01T21:10:00Z")
    assert code == 1 and report["unready_sites"] == ["cerro-alto"]


def test_facility_cli_outage_and_errors(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_facility_cli(blank_db)
    capsys.readouterr()
    code, outage = json_cmd(
        blank_db,
        capsys,
        "power outage-create out-1 --site cerro-alto "
        "--started-at 2027-03-01T21:00:00Z --cause grid-failure --system grid-1",
    )
    assert code == 0 and outage["status"] == "ongoing"
    code, ended = json_cmd(
        blank_db,
        capsys,
        "power outage-end out-1 --ended-at 2027-03-01T22:30:00Z",
    )
    assert code == 0 and ended["duration_minutes"] == 90
    listed = run_json(blank_db, capsys, "power outage-list --site cerro-alto")
    assert listed["total"] == 1
    shown = run_json(blank_db, capsys, "power outage-show out-1")
    assert shown["affected_power_systems"] == ["grid-1"]
    # Open first, then engage: close stays allowed, re-open is gated.
    assert run_cmd(blank_db, "enclosure open dome-1 --at 2027-03-01T21:55:00Z") == 0
    assert (
        run_cmd(
            blank_db,
            "interlock engage hold-1 --scope-type site --scope-code cerro-alto "
            "--type manual-hold --reason inspection",
            actor="safety-lead",
        )
        == 0
    )
    capsys.readouterr()
    # Close is never gated; validation failures exit 2.
    assert run_cmd(blank_db, "enclosure close dome-1 --at 2027-03-01T22:00:00Z") == 0
    capsys.readouterr()
    assert run_cmd(blank_db, "enclosure open dome-1 --at 2027-03-01T22:05:00Z") == 1
    assert "safety_interlock_engaged" in capsys.readouterr().err
    assert (
        run_cmd(
            blank_db,
            "cooling create bad-1 --site cerro-alto --kind hvac --setpoint-c 18.05",
        )
        == 2
    )
    assert run_cmd(blank_db, "enclosure show nowhere") == 1
    assert run_cmd(blank_db, "facility readiness --site nowhere") == 1
