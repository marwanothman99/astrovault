"""CLI surface for astro/visibility/schedule and constraint flags."""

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


def test_astro_lst_altaz_separation(db: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    payload = run_json(db, capsys, "astro lst --site cerro-alto --at 2000-01-01T12:00:00Z")
    assert payload["gmst_deg"] == pytest.approx(280.4606, abs=0.001)
    assert payload["lst_deg"] == pytest.approx(280.4606 - 70.7, abs=0.001)
    assert payload["julian_date"] == pytest.approx(2451545.0)
    payload = run_json(db, capsys, "astro lst --longitude 0 --at 2000-01-01T12:00:00Z")
    assert payload["lst_sexagesimal"].startswith("18:41:50")
    code, _payload = json_cmd(db, capsys, "astro lst --at 2000-01-01T12:00:00Z")
    assert code == 2  # neither site nor longitude
    code, _payload = json_cmd(
        db, capsys, "astro lst --site cerro-alto --longitude 0 --at 2000-01-01T12:00:00Z"
    )
    assert code == 2  # both
    payload = run_json(
        db, capsys, "astro altaz --site cerro-alto --target m31 --at 2027-03-02T04:43:00Z"
    )
    assert payload["target_code"] == "m31"
    assert -90.0 <= payload["altitude_deg"] <= 90.0
    payload = run_json(
        db,
        capsys,
        "astro altaz --site cerro-alto --ra-deg 100 --dec-deg -30 --at 2027-03-02T04:43:00Z",
    )
    assert payload["ra_deg"] == 100.0
    code, _payload = json_cmd(
        db, capsys, "astro altaz --site cerro-alto --target m31 --ra-deg 1 --dec-deg 2"
    )
    assert code == 2
    code, _payload = json_cmd(db, capsys, "astro altaz --site cerro-alto --ra-deg 360 --dec-deg 0")
    assert code == 2
    code, _payload = json_cmd(db, capsys, "astro altaz --site cerro-alto")
    assert code == 2  # no coordinates at all
    assert (
        run_cmd(
            db,
            "target create m42 --name Orion --object-type nebula " "--ra 05:35:17 --dec=-05:23:28",
        )
        == 0
    )
    payload = run_json(db, capsys, "astro separation m31 m42")
    assert 75.0 < payload["separation_deg"] < 85.0  # M31 to M42
    assert payload["separation_arcmin"] == pytest.approx(payload["separation_deg"] * 60, abs=0.1)


def test_astro_twilight_moon_visibility(db: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    payload = run_json(db, capsys, "astro twilight --site cerro-alto --date 2027-03-01")
    assert payload["astronomical"]["status"] == "normal"
    assert payload["civil"]["dark_minutes"] > payload["astronomical"]["dark_minutes"]
    assert payload["sun"]["dusk_at"] < payload["astronomical"]["dusk_at"]
    payload = run_json(db, capsys, "astro moon --at 2000-01-21T04:44:00Z --target m31")
    assert payload["phase"] == "full"
    assert payload["illumination_percent"] > 98.0
    assert 0.0 <= payload["separation_deg"] <= 180.0
    payload = run_json(db, capsys, "visibility target m31 --site cerro-alto --date 2027-03-01")
    assert payload["target_code"] == "m31"
    assert payload["classification"] in ("circumpolar", "never_above_limit", "rises_and_sets")
    payload = run_json(
        db,
        capsys,
        "visibility target m31 --site cerro-alto --date 2027-03-01 --min-altitude 30",
    )
    assert payload["min_altitude_deg"] == 30.0


def test_proposal_constraints_cli(db: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    payload = run_json(db, capsys, "proposal constraints prop-1")
    assert payload["min_altitude_tenths"] == 200
    assert payload["twilight_level"] == "astronomical"
    code, payload = json_cmd(
        db, capsys, "proposal set-constraints prop-1 --max-airmass 1.5 --twilight-level nautical"
    )
    assert code == 0 and payload["max_airmass_tenths"] == 15
    assert payload["twilight_level"] == "nautical"
    assert run_cmd(db, "proposal set-constraints prop-1") == 2  # nothing given
    # Constraint flags on create.
    assert (
        run_cmd(
            db,
            "proposal create prop-2 --cycle cycle-2027a --pi pi-1 --title Second "
            "--abstract Text --science-category stellar --requested-hours 5 "
            "--min-altitude-deg 25.5 --max-moon-illumination-percent 50",
        )
        == 0
    )
    payload = run_json(db, capsys, "proposal constraints prop-2")
    assert payload["min_altitude_tenths"] == 255
    assert payload["max_moon_illumination_percent"] == 50


def test_run_check_visibility_cli_partial_exit(db: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    # Seeded run-1 is 20:00-23:00 UTC, local afternoon at cerro-alto.
    code, payload = json_cmd(db, capsys, "run check-visibility run-1")
    assert code == 1
    assert payload["ok"] is False and payload["violation_count"] > 0
    # Enforced creation in daylight refuses; unenforced succeeds.
    assert (
        run_cmd(
            db,
            "run create run-day --allocation 1 --telescope tel-1 --observer pi-1 "
            "--starts-at 2027-03-03T20:00:00Z --ends-at 2027-03-03T21:00:00Z "
            "--enforce-visibility",
        )
        == 1
    )
    assert (
        run_cmd(
            db,
            "run create run-night --allocation 1 --telescope tel-1 --observer pi-1 "
            "--starts-at 2027-03-03T02:00:00Z --ends-at 2027-03-03T04:00:00Z "
            "--enforce-visibility",
        )
        == 0
    )
    code, payload = json_cmd(db, capsys, "run check-visibility run-night")
    assert code == 0 and payload["ok"] is True  # empty plan


def test_schedule_suggest_and_apply_cli(db: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    # m31 from cerro-alto on 2027-03-01 night: check suggest exit semantics
    # with a schedulable and an unschedulable candidate mix.
    assert (
        run_cmd(
            db,
            "target create south-1 --name South --object-type star " "--ra-deg 160 --dec-deg -30",
        )
        == 0
    )
    code, payload = json_cmd(
        db,
        capsys,
        "schedule suggest --telescope tel-1 --date 2027-03-01 --allocation 1 "
        "--candidate south-1:60",
    )
    assert code == 0, payload
    assert payload["blocks"][0]["target_code"] == "south-1"
    assert (
        run_cmd(
            db, "target create north-1 --name North --object-type star " "--ra-deg 10 --dec-deg 85"
        )
        == 0
    )
    code, payload = json_cmd(
        db,
        capsys,
        "schedule suggest --telescope tel-1 --date 2027-03-01 --allocation 1 "
        "--candidate south-1:60 --candidate north-1:30",
    )
    assert code == 1  # partial: north-1 unscheduled
    assert payload["unscheduled"][0]["reason"] == "never_visible"
    code, payload = json_cmd(
        db,
        capsys,
        "schedule apply queue-1 --telescope tel-1 --date 2027-03-01 --allocation 1 "
        "--observer pi-1 --instrument cam-1 --candidate south-1:60",
    )
    assert code == 0 and payload["applied"] is True
    assert payload["run"]["code"] == "queue-1"
    payload = run_json(db, capsys, "run list-targets queue-1")
    assert payload["total"] == 1
    # Text mode renders the report too.
    assert run_cmd(db, "astro twilight --site cerro-alto --date 2027-03-01") == 0
    assert "astronomical" in capsys.readouterr().out
