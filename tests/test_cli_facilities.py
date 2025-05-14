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


def test_facility_cli_strict_actor_permissions(
    blank_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Enclosure mutations need safety; power/cooling/network registry-write."""
    from tests.conftest import run_strict

    assert run_cmd(blank_db, SITE_CMD) == 0
    assert run_cmd(blank_db, "actor create root --name Root --role admin", actor="root") == 0
    for actor_cmd in (
        "actor create op-1 --name Olive --role operator",
        "actor create safe-1 --name Sara --role safety-officer",
    ):
        assert run_cmd(blank_db, actor_cmd, actor="root") == 0
    capsys.readouterr()
    enclosure_create = (
        "enclosure create dome-1 --site cerro-alto --kind dome "
        "--slew-rate-milli-deg-per-sec 1000"
    )
    # Operator holds registry-write but not safety: enclosure refused.
    assert run_strict(blank_db, enclosure_create, actor="op-1") == 1
    assert "permission_denied" in capsys.readouterr().err
    assert run_strict(blank_db, enclosure_create, actor="safe-1") == 0
    capsys.readouterr()
    # Safety-officer holds safety but not registry-write: power refused.
    power_create = "power create grid-1 --site cerro-alto --kind grid --capacity-watts 3000"
    assert run_strict(blank_db, power_create, actor="safe-1") == 1
    assert run_strict(blank_db, power_create, actor="op-1") == 0
    capsys.readouterr()
    # Reads stay open to every registered actor in strict mode.
    assert run_strict(blank_db, "facility readiness --site cerro-alto", actor="op-1") == 1
    capsys.readouterr()
    assert run_strict(blank_db, "enclosure list", actor="safe-1") == 0


def test_facility_cli_audit_and_paging(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_facility_cli(blank_db)
    capsys.readouterr()
    assert run_cmd(blank_db, "enclosure open dome-1 --at 2027-03-01T20:00:00Z") == 0
    capsys.readouterr()
    audit = run_json(blank_db, capsys, "audit list --entity enclosure --entity-id dome-1")
    actions = [row["action"] for row in audit["records"]]
    assert actions == ["enclosure.open", "enclosure.close", "enclosure.create"]
    # Paged reports honour limit/offset while total stays complete.
    for index in range(3):
        assert (
            run_cmd(
                blank_db,
                f"power create gen-{index} --site cerro-alto --kind generator "
                "--capacity-watts 1000",
            )
            == 0
        )
    capsys.readouterr()
    page = run_json(blank_db, capsys, "power load --limit 2 --offset 1")
    assert page["total"] == 4
    assert len(page["records"]) == 2
    assert page["records"][0]["power_system_code"] == "gen-1"
    listed = run_json(blank_db, capsys, "enclosure list --status operational --search dome")
    assert listed["total"] == 1
    assert listed["records"][0]["shutter_state"] == "open"
    queue = run_json(
        blank_db,
        capsys,
        "network transfer --link link-1 --bytes 450000000 --throughput-mbps 1000",
    )
    assert queue["estimated_seconds"] == 4
    sla = run_json(
        blank_db, capsys, "network sla --from 2027-03-01 --to 2027-03-01 --target-bps 10000"
    )
    assert sla["ok"] is True
    deviation = run_json(blank_db, capsys, "cooling deviation --system hvac-1 --limit 1")
    assert deviation["total"] == 1
    assert deviation["records"][0]["cooling_system_code"] == "hvac-1"


def test_facility_cli_catalogue_filters_and_bounds(
    blank_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """CLI list filters, status verbs, and validation exits per group."""
    seed_facility_cli(blank_db)
    capsys.readouterr()
    commands = (
        "enclosure create roll-1 --site cerro-alto --kind roll-off "
        "--slew-rate-milli-deg-per-sec 500",
        "power create gen-1 --site cerro-alto --kind generator --capacity-watts 1500",
        "cooling create chiller-1 --site cerro-alto --kind chiller --setpoint-c 10.0",
        "network create link-2 --site cerro-alto --provider BackupCo --bandwidth-mbps 100",
    )
    for command in commands:
        assert run_cmd(blank_db, command) == 0, command
    capsys.readouterr()

    enclosures = run_json(blank_db, capsys, "enclosure list --kind roll-off --search roll")
    assert enclosures["total"] == 1
    assert enclosures["records"][0]["code"] == "roll-1"
    systems = run_json(blank_db, capsys, "power list --kind generator --site cerro-alto")
    assert systems["records"][0]["capacity_watts"] == 1500
    cooling_systems = run_json(blank_db, capsys, "cooling list --kind chiller")
    assert cooling_systems["records"][0]["setpoint_c"] == "10"
    links = run_json(blank_db, capsys, "network list --search Backup")
    assert links["records"][0]["provider"] == "BackupCo"

    status_commands = (
        "enclosure status roll-1 maintenance",
        "power status gen-1 maintenance",
        "cooling status chiller-1 maintenance",
        "network status link-2 maintenance",
    )
    for command in status_commands:
        assert run_cmd(blank_db, command) == 0, command
    capsys.readouterr()
    maintained = run_json(blank_db, capsys, "network list --status maintenance")
    assert maintained["total"] == 1
    assert maintained["records"][0]["code"] == "link-2"

    # Unknown scopes are answered not-found (1); bad bounds are
    # unusable input (2), consistently across the report groups.
    refused = (
        ("power load --site nowhere", 1),
        ("cooling deviation --system nowhere", 1),
        ("network sla --site nowhere", 1),
        ("power load --limit 0", 2),
        ("network sla --target-bps 10001", 2),
        ("facility readiness --site cerro-alto --sla-target-bps -1", 2),
    )
    for command, expected in refused:
        assert run_cmd(blank_db, command) == expected, command
        capsys.readouterr()
