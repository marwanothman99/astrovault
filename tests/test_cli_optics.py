"""Optics CLI end to end: mirror, cleaning, iq, throughput groups.

The flow test seats a primary, proves a second installed primary
conflicts with exit 1, cleans and inspects the seated mirror, and
reads the recoat-due partial answer. The report test drives the
optic-train, cleaning-effectiveness, and per-night IQ commands:
the train is ok in March 2027 and weak by March 2028, the wet-wash
cleaning gains exactly 150 bps, and two seeded nights report a
median of nightly medians of 800 milli-arcsec while an empty
range exits 1. Strict mode proves optics mutations need the
registry-write permission group.
"""

from pathlib import Path

import pytest

from tests.conftest import json_cmd, run_cmd, run_json, run_strict

MIRROR_CREATE = (
    "mirror create m1-primary --telescope tel-1 --role primary "
    "--diameter-m 2.2 --substrate zerodur --coating aluminium "
    "--coated-on 2027-01-15 --reflectivity-bps 8600"
)


def test_optics_cli_flow(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_cmd(db, MIRROR_CREATE) == 0
    assert run_cmd(db, MIRROR_CREATE.replace("m1-primary", "m1-spare")) == 0
    assert run_cmd(db, "mirror install m1-primary --at 2027-02-01T10:00:00Z") == 0
    # Second installed primary conflicts (exit 1, typed code on stderr).
    capsys.readouterr()
    assert run_cmd(db, "mirror install m1-spare --at 2027-02-01T11:00:00Z") == 1
    assert "mirror_role_occupied" in capsys.readouterr().err
    code, cleaned = json_cmd(
        db,
        capsys,
        "mirror clean m1-primary --cleaned-at 2027-03-01T10:00:00Z "
        "--method co2-snow --before-bps 8400 --after-bps 8550",
    )
    assert code == 0 and cleaned["gain_bps"] == 150
    shown = run_json(db, capsys, "mirror show m1-primary --as-of 2027-05-17")
    assert shown["predicted_reflectivity_bps"] == 8499
    assert shown["recoat_due"] is True
    forecast = run_json(db, capsys, "mirror predict m1-primary --on 2027-05-16")
    assert forecast["predicted_reflectivity_bps"] == 8500
    assert forecast["recoat_due_on"] == "2027-05-17"
    # Recoat-due is a partial answer while the primary is due.
    code, report = json_cmd(db, capsys, "mirror recoat-due --as-of 2027-05-17")
    assert code == 1 and report["mirrors_due"] == 2  # spare is due too
    code, report = json_cmd(db, capsys, "mirror recoat-due --as-of 2027-03-01")
    assert code == 0 and report["ok"] is True
    events = run_json(db, capsys, "mirror events --mirror m1-primary")
    assert [row["event"] for row in events["records"]] == ["clean", "install"]
    cleanings = run_json(db, capsys, "cleaning list --mirror m1-primary")
    assert cleanings["total"] == 1
    cleaning = run_json(db, capsys, "cleaning show 1")
    assert cleaning["method"] == "co2-snow"


def test_iq_and_throughput_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for recorded_at, seeing in (
        ("2027-03-01T20:00:00Z", "0.8"),
        ("2027-03-01T22:00:00Z", "1.0"),
        ("2027-03-02T00:00:00Z", "1.2"),
        ("2027-03-02T02:00:00Z", "0.6"),
    ):
        assert (
            run_cmd(
                db,
                f"iq record --site cerro-alto --recorded-at {recorded_at} "
                f"--source dimm --seeing {seeing} --sky-brightness 21.5",
            )
            == 0
        )
    capsys.readouterr()
    summary = run_json(db, capsys, "iq summary --site cerro-alto --night 2027-03-01")
    assert summary["seeing_milli_arcsec"]["median"] == 800
    assert summary["readings"] == 4
    code, empty = json_cmd(db, capsys, "iq summary --site cerro-alto --night 2027-03-09")
    assert code == 1 and empty["readings"] == 0
    listed = run_json(db, capsys, "iq list --site cerro-alto --source dimm")
    assert listed["total"] == 4

    assert (
        run_cmd(
            db,
            "throughput record --instrument cam-1 --filter V "
            "--measured-on 2027-01-15 --throughput-bps 5000 "
            "--zeropoint 19.25 --extinction 0.15",
        )
        == 0
    )
    assert (
        run_cmd(
            db,
            "throughput record --instrument cam-1 --filter V "
            "--measured-on 2027-02-15 --throughput-bps 4500 --zeropoint 19.14",
        )
        == 0
    )
    capsys.readouterr()
    code, trend = json_cmd(db, capsys, "throughput trend --instrument cam-1")
    assert code == 1 and trend["declining_pairs"] == 1
    assert trend["records"][0]["drift_bps"] == -1000
    plan = run_json(
        db,
        capsys,
        "throughput exposure --instrument cam-1 --filter V --magnitude 20 "
        "--target-snr 10 --sky-brightness 28 --pixel-scale 0.5 "
        "--throughput-bps 5000",
    )
    assert plan["required_seconds"] == 200
    # Unreachable target: typed refusal, exit 1.
    capsys.readouterr()
    assert (
        run_cmd(
            db,
            "throughput exposure --instrument cam-1 --filter V --magnitude 25 "
            "--target-snr 100 --sky-brightness 21.5 --pixel-scale 0.5",
        )
        == 1
    )
    assert "snr_unreachable" in capsys.readouterr().err


def test_optics_cli_validation_and_strict(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # Above the aluminium fresh cap: validation exit 2.
    capsys.readouterr()
    assert run_cmd(db, MIRROR_CREATE.replace("8600", "9400")) == 2
    assert "reflectivity_above_fresh_cap" in capsys.readouterr().err
    assert run_cmd(db, "mirror show ghost-1") == 1
    capsys.readouterr()
    # Strict mode: optics mutations need registry-write (operator holds
    # it, observer does not); reads stay open.
    assert run_cmd(db, "actor create root --name Root --role admin", actor="root") == 0
    assert run_cmd(db, "actor create op-1 --name Olive --role operator", actor="root") == 0
    assert run_cmd(db, "actor create obs-1 --name Obs --role observer", actor="root") == 0
    capsys.readouterr()
    assert run_strict(db, MIRROR_CREATE, actor="obs-1") == 1
    assert "permission_denied" in capsys.readouterr().err
    assert run_strict(db, MIRROR_CREATE, actor="op-1") == 0
    capsys.readouterr()
    assert run_strict(db, "mirror list", actor="obs-1") == 0


def test_optics_cli_reports(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run_cmd(db, MIRROR_CREATE) == 0
    assert run_cmd(db, "mirror install m1-primary --at 2027-02-01T10:00:00Z") == 0
    capsys.readouterr()
    train = run_json(db, capsys, "mirror train --telescope tel-1 --as-of 2027-03-01")
    assert train["ok"] is True
    assert train["combined_reflectivity_bps"] == 8563
    assert train["weakest_mirror"] == "m1-primary"
    code, weak = json_cmd(db, capsys, "mirror train --telescope tel-1 --as-of 2028-03-01")
    assert code == 1 and weak["mirrors_below_threshold"] == ["m1-primary"]
    assert (
        run_cmd(
            db,
            "cleaning record --mirror m1-primary "
            "--cleaned-at 2027-03-01T18:00:00Z --method wet-wash "
            "--before-bps 8400 --after-bps 8550",
        )
        == 0
    )
    capsys.readouterr()
    effectiveness = run_json(db, capsys, "cleaning effectiveness")
    assert effectiveness["records"][0]["mean_gain_bps"] == 150
    assert effectiveness["records"][0]["methods"] == {"wet-wash": 1}
    for recorded_at, seeing in (
        ("2027-03-01T20:00:00Z", "0.8"),
        ("2027-03-02T20:00:00Z", "0.9"),
    ):
        assert (
            run_cmd(
                db,
                f"iq record --site cerro-alto --recorded-at {recorded_at} "
                f"--source monitor --seeing {seeing}",
            )
            == 0
        )
    capsys.readouterr()
    nights = run_json(db, capsys, "iq nights --site cerro-alto --from 2027-03-01 --to 2027-03-02")
    assert nights["nights"] == 2
    assert nights["median_of_nightly_medians_milli_arcsec"] == 800
    code, empty = json_cmd(
        db, capsys, "iq nights --site cerro-alto --from 2027-05-01 --to 2027-05-02"
    )
    assert code == 1 and empty["ok"] is False
