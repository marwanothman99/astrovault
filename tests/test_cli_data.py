import json
from pathlib import Path

import pytest

from astrovault.cli import main
from tests.conftest import run_cmd, run_json
from tests.test_calibration_frames import checksum

SETUP = [
    'site create cerro-alto --name "Cerro Alto" --latitude -30.2 --longitude -70.7 '
    "--elevation-m 2200",
    "telescope create tel-1 --site cerro-alto --name Reflector --aperture-m 2.2 "
    "--focal-ratio 8 --mount equatorial",
    "instrument create cam-1 --name Camera --kind imager",
    "instrument mount cam-1 --telescope tel-1",
    "institution create astro-inst --name Institute",
    "investigator create pi-1 --institution astro-inst --name Pat "
    "--email pat@example.org --role principal-investigator",
    "investigator create rev-1 --institution astro-inst --name Rue "
    "--email rue@example.org --role observer",
    "cycle create cycle-2027a --name 2027A --starts-on 2027-02-01 "
    "--ends-on 2027-07-31 --min-reviews 1 --max-requested-hours 100",
    "cycle status cycle-2027a open",
    "proposal create prop-1 --cycle cycle-2027a --pi pi-1 --title Transits "
    "--abstract We-observe --science-category exoplanets --requested-hours 40",
    "proposal submit prop-1",
    "cycle status cycle-2027a review",
    "review add --proposal prop-1 --reviewer rev-1 --score 9 --recommendation accept",
    "proposal decide prop-1 accepted",
    "allocation award --proposal prop-1 --telescope tel-1 --hours 10",
    "target create m31 --name Andromeda --object-type galaxy --ra 00:42:44.3 --dec=+41:16:09",
    "run create run-1 --allocation 1 --telescope tel-1 --instrument cam-1 "
    "--observer pi-1 --starts-at 2027-03-01T20:00:00Z --ends-at 2027-03-01T23:00:00Z",
    "run add-target run-1 --target m31 --sequence 1 --planned-minutes 90",
]


def seed_cli(db: Path) -> None:
    for command in SETUP:
        assert run_cmd(db, command) == 0, command


def test_calibration_cli_and_coverage_exit_codes(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "n.db"
    seed_cli(db)
    assert (
        run_cmd(
            db,
            "calibration-plan create flat-nightly --instrument cam-1 --kind flat "
            "--cadence nightly --required-count 2 --exposure-seconds 2.5",
        )
        == 0
    )
    capsys.readouterr()
    plan = run_json(db, capsys, "calibration-plan show flat-nightly")
    assert plan["exposure_ms"] == 2500 and plan["exposure_seconds"] == "2.5"
    for number in (1, 2):
        assert (
            run_cmd(
                db,
                "calibration-frame record --plan flat-nightly --run run-1 "
                f"--captured-at 2027-03-01T19:0{number}:00Z --file cal/flat-{number}.fits "
                f"--checksum {checksum(number)}",
            )
            == 0
        )
    capsys.readouterr()
    frames = run_json(db, capsys, "calibration-frame list --plan flat-nightly")
    assert frames["total"] == 2
    # Coverage deficit: report prints, exit 1.
    assert (
        main(
            [
                "--db",
                str(db),
                "--json",
                "calibration-plan",
                "coverage",
                "--from",
                "2027-03-01",
                "--to",
                "2027-03-01",
            ]
        )
        == 1
    )
    report = json.loads(capsys.readouterr().out)
    assert report["deficit_count"] == 1
    assert report["deficits"][0]["deficit"] == 2
    assert run_cmd(db, "calibration-frame accept 1") == 0
    assert run_cmd(db, "calibration-frame reject 2 --reason cloud") == 0
    assert run_cmd(db, "calibration-frame reject 2 --reason again") == 1  # terminal
    capsys.readouterr()
    assert (
        main(
            [
                "--db",
                str(db),
                "--json",
                "calibration-plan",
                "coverage",
                "--from",
                "2027-03-01",
                "--to",
                "2027-03-01",
                "--kind",
                "flat",
            ]
        )
        == 1  # one accepted of two required
    )
    capsys.readouterr()
    assert run_cmd(db, "calibration-plan status flat-nightly retired") == 0
    capsys.readouterr()
    assert (
        main(
            [
                "--db",
                str(db),
                "--json",
                "calibration-plan",
                "coverage",
                "--from",
                "2027-03-01",
                "--to",
                "2027-03-01",
            ]
        )
        == 0  # retired plans are not reported
    )
    capsys.readouterr()
    # Validation failure exits 2; unknown plan exits 1.
    assert (
        run_cmd(
            db,
            "calibration-plan create bad --instrument cam-1 --kind flat --cadence nightly "
            "--required-count 1 --exposure-seconds 0.0001",
        )
        == 2
    )
    assert run_cmd(db, "calibration-plan show ghost") == 1
    capsys.readouterr()


def test_exposure_product_archive_cli_end_to_end(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = tmp_path / "n.db"
    seed_cli(db)
    assert (
        run_cmd(
            db,
            "exposure create --run run-1 --target m31 --instrument cam-1 "
            "--started-at 2027-03-01T20:05:00Z --duration-seconds 600 --filter V "
            "--seeing-arcsec 1.25 --airmass 1.4",
        )
        == 0
    )
    capsys.readouterr()
    exposure = run_json(db, capsys, "exposure show 1")
    assert exposure["seeing_arcsec"] == "1.25" and exposure["ends_at"].endswith("20:15:00Z")
    # Capture before the run starts is a state error (exit 1).
    assert run_cmd(db, "exposure capture 1") == 1
    assert run_cmd(db, "run start run-1") == 0
    assert run_cmd(db, "exposure capture 1") == 0
    capsys.readouterr()
    assert (
        run_cmd(
            db,
            f"product create raw-1 --type raw --pipeline ingest --pipeline-version 1.0 "
            f"--file data/raw-1.fits --size-bytes 1000 --checksum {checksum(11)} --exposure 1 "
            "--proprietary-until 2027-12-31",
        )
        == 0
    )
    capsys.readouterr()
    # Embargoed access: report prints, exit 1; after embargo, exit 0.
    assert (
        main(["--db", str(db), "--json", "product", "access", "raw-1", "--on", "2027-06-01"]) == 1
    )
    assert json.loads(capsys.readouterr().out)["access"] == "embargoed"
    assert (
        main(["--db", str(db), "--json", "product", "access", "raw-1", "--on", "2028-01-01"]) == 0
    )
    capsys.readouterr()
    assert run_cmd(db, "product validate raw-1") == 0
    assert (
        run_cmd(
            db,
            "archive location-create tape-1 --name Tape --medium tape --capacity-bytes 1500",
        )
        == 0
    )
    assert run_cmd(db, "archive add raw-1 --location tape-1") == 0
    capsys.readouterr()
    location = run_json(db, capsys, "archive location-show tape-1")
    assert location["used_bytes"] == 1000 and location["free_bytes"] == 500
    found = run_json(db, capsys, "archive search --target m31 --status archived")
    assert found["total"] == 1 and found["records"][0]["code"] == "raw-1"
    embargo = run_json(db, capsys, "archive embargo --on 2027-06-01")
    assert embargo["embargoed_count"] == 1 and embargo["embargoed_bytes"] == 1000
    verify = run_json(db, capsys, "archive verify")
    assert verify["ok"] is True
    lineage = run_json(db, capsys, "product lineage raw-1")
    assert lineage["depth"] == 0
    # Withdraw frees capacity; requesting the withdrawn product exits 1.
    assert run_cmd(db, "product withdraw raw-1 --reason corrupt") == 0
    capsys.readouterr()
    assert run_json(db, capsys, "archive location-show tape-1")["used_bytes"] == 0
    assert main(["--db", str(db), "--json", "product", "access", "raw-1"]) == 1
    capsys.readouterr()
    locations = run_json(db, capsys, "archive location-list --medium tape")
    assert locations["total"] == 1
    products = run_json(db, capsys, "product list --type raw --run run-1")
    assert products["total"] == 1
    exposures = run_json(db, capsys, "exposure list --run run-1 --status captured")
    assert exposures["total"] == 1
