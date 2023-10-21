import json
import shlex
from pathlib import Path

import pytest

from astrovault.cli import main
from tests.conftest import run_cmd, run_json


def json_cmd(
    db: Path, capsys: pytest.CaptureFixture[str], command: str, actor: str = "ops"
) -> tuple[int, dict]:
    capsys.readouterr()
    code = main(["--db", str(db), "--actor", actor, "--json", *shlex.split(command)])
    out = capsys.readouterr().out
    return code, json.loads(out) if out.strip() else {}


def test_maintenance_cli_partial_answer_and_due(db: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    code, window = json_cmd(
        db,
        capsys,
        "maintenance create site-work --scope-type site --scope-code cerro-alto "
        "--kind upgrade --starts-at 2027-03-01T18:00:00Z --ends-at 2027-03-02T06:00:00Z "
        "--description Dome-drive-upgrade --assigned-to pi-1",
    )
    assert code == 1  # run-1 is affected: partial answer, window still created
    assert window["affected_run_codes"] == ["run-1"]
    assert window["blocks_scheduling"] is True
    listed = run_json(db, capsys, "maintenance list --scope-type site")
    assert listed["total"] == 1
    assert run_cmd(db, "maintenance status site-work active") == 0
    # A new run inside the blocking window is refused.
    assert (
        run_cmd(
            db,
            "run create run-2 --allocation 1 --telescope tel-1 --observer co-1 "
            "--starts-at 2027-03-02T01:00:00Z --ends-at 2027-03-02T03:00:00Z",
        )
        == 1
    )
    assert run_cmd(db, "maintenance status site-work completed") == 0
    shown = run_json(db, capsys, "maintenance show site-work")
    assert shown["status"] == "completed" and shown["completed_at"] is not None
    code, due = json_cmd(db, capsys, "maintenance due --as-of 2027-03-05T00:00:00Z")
    assert code == 1 and due["overdue_count"] >= 1  # nothing preventive completed
    assert (
        run_cmd(db, "maintenance set-interval --scope-type telescope --scope-code tel-1 --days 90")
        == 0
    )
    code, due = json_cmd(db, capsys, "maintenance due --interval-days 3650")
    assert code == 1  # never-maintained assets stay overdue at any interval


def test_interlock_and_incident_cli(db: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    assert (
        run_cmd(
            db,
            "interlock engage wind-stop --scope-type site --scope-code cerro-alto "
            "--type wind-limit --reason gusts",
        )
        == 0
    )
    # Segregation: the engager (ops) cannot release; night-ops can.
    assert run_cmd(db, "interlock release wind-stop") == 1
    assert run_cmd(db, "run start run-1") == 1  # engaged interlock refuses start
    assert run_cmd(db, "interlock release wind-stop --reason calm", actor="night-ops") == 0
    engaged = run_json(db, capsys, "interlock list --status released")
    assert engaged["total"] == 1
    code, incident = json_cmd(
        db,
        capsys,
        "incident create inc-1 --scope-type telescope --scope-code tel-1 "
        "--severity critical --title Drive-fault --run run-1",
    )
    assert code == 0 and incident["operator_action_required"] is True
    code, escalated = json_cmd(
        db,
        capsys,
        "incident escalate inc-1 --interlock inc-1-hold --window inc-1-emergency "
        "--window-starts-at 2027-03-05T08:00:00Z --window-ends-at 2027-03-06T08:00:00Z",
    )
    assert code == 0
    assert escalated["interlock"]["interlock_type"] == "manual-hold"
    assert escalated["maintenance_window"]["kind"] == "emergency"
    assert escalated["incident"]["status"] == "investigating"
    assert run_cmd(db, "incident status inc-1 resolved") == 2  # resolution required
    assert run_cmd(db, "incident status inc-1 resolved --resolution Encoder-replaced") == 0
    incidents = run_json(db, capsys, "incident list --severity critical")
    assert incidents["records"][0]["status"] == "resolved"


def test_conditions_cli_and_run_override(db: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    code, evaluation = json_cmd(db, capsys, "conditions evaluate --site cerro-alto")
    assert code == 1 and evaluation["status"] == "unknown"
    thresholds = run_json(db, capsys, "conditions thresholds --site cerro-alto")
    assert thresholds["configured"] is False and thresholds["max_wind_ms"] == "15"
    assert (
        run_cmd(
            db,
            "conditions set-thresholds --site cerro-alto --max-wind-ms 12.5 "
            "--max-humidity 70 --min-temperature-c -5 --max-temperature-c 25",
        )
        == 0
    )
    from astrovault.validation import format_datetime, utc_now

    now = format_datetime(utc_now().replace(second=0, microsecond=0))
    code, reading = json_cmd(
        db,
        capsys,
        f"conditions add --site cerro-alto --recorded-at {now} --temperature-c 8.5 "
        "--humidity 40 --wind-speed-ms 20 --wind-direction 270 --pressure-hpa 780.4 "
        "--seeing-arcsec 1.25 --cloud-cover 10",
    )
    assert code == 0 and reading["wind_speed_tenths"] == 200
    code, evaluation = json_cmd(db, capsys, "conditions evaluate --site cerro-alto")
    assert code == 1 and evaluation["status"] == "unsafe"
    assert evaluation["breaches"][0]["threshold"] == "wind_speed_ms"
    latest = run_json(db, capsys, "conditions latest")
    assert latest["records"][0]["site_code"] == "cerro-alto"
    readings = run_json(db, capsys, "conditions list --site cerro-alto")
    assert readings["total"] == 1
    # Unsafe conditions refuse the start; an audited override allows it.
    assert run_cmd(db, "run start run-1") == 1
    assert run_cmd(db, "run start run-1 --override-conditions crew-present", actor="night-ops") == 0
    audit = run_json(db, capsys, "audit list --entity run --entity-id run-1")
    start = next(e for e in audit["records"] if e["action"] == "run.in_progress")
    assert start["detail"]["conditions_override_actor"] == "night-ops"
    metrics = run_json(db, capsys, "metrics")
    assert metrics["safety"]["engaged_interlocks"] == 0
