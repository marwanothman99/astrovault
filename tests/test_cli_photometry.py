"""CLI end-to-end: photometry, lightcurve, and standard-star groups.

Walks the operator path in one database: register instruments
and targets, declare comparison and standard stars, record and
ingest points, calibrate differentially, read the zero-point
and extinction fit, run light-curve statistics/classification,
and time eclipses -- asserting exit codes, including the
partial answers (ingest row failure, unmeasured comparison
stars, unmeasured standards).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.conftest import json_cmd, run_cmd

SETUP = (
    "instrument create cam-1 --name Camera --kind imager",
    "target create var-1 --name Variable --object-type star --ra-deg 150 --dec-deg -30",
    "target create comp-1 --name Comparison --object-type star --ra-deg 150.1 --dec-deg -30",
    "target create std-1 --name Standard --object-type star --ra-deg 151 --dec-deg -30",
    "photometry comp-add --target var-1 --comp comp-1 --filter V --known-magnitude 10.000",
    "standard-star create std-a --target std-1 --status active",
    "standard-star magnitude-add --standard std-a --filter V --magnitude 9.000",
    "photometry record --target comp-1 --at 2027-03-01T01:00:00Z --filter V "
    "--magnitude 10.320 --uncertainty 0.020 --instrument cam-1",
    "photometry record --target var-1 --at 2027-03-01T01:10:00Z --filter V "
    "--magnitude 12.500 --uncertainty 0.020 --instrument cam-1",
    "photometry record --target std-1 --at 2027-03-01T02:00:00Z --filter V "
    "--magnitude 9.350 --uncertainty 0.020 --instrument cam-1 --airmass 1.000",
    "photometry record --target std-1 --at 2027-03-01T03:00:00Z --filter V "
    "--magnitude 9.425 --uncertainty 0.020 --instrument cam-1 --airmass 1.500",
    "photometry record --target std-1 --at 2027-03-01T04:00:00Z --filter V "
    "--magnitude 9.500 --uncertainty 0.020 --instrument cam-1 --airmass 2.000",
)


def _setup(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for command in SETUP:
        assert run_cmd(db, command, capsys=capsys) == 0, command


def test_photometry_cli_flow(
    blank_db: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    _setup(blank_db, capsys)
    code, payload = json_cmd(
        blank_db,
        capsys,
        "photometry calibrate --target var-1 --filter V --instrument cam-1 --night 2027-03-01",
    )
    assert code == 0 and payload["offset_milli"] == 320
    assert payload["records"][0]["calibrated_milli"] == 12_180
    # No comparison measured on 2027-03-02: partial answer, exit 1.
    code, payload = json_cmd(
        blank_db,
        capsys,
        "photometry calibrate --target var-1 --filter V --instrument cam-1 --night 2027-03-02",
    )
    assert code == 1 and payload["ok"] is False
    code, payload = json_cmd(
        blank_db,
        capsys,
        "standard-star zero-point --filter V --instrument cam-1 --night 2027-03-01",
    )
    assert code == 0 and payload["zero_point_milli"] == 425
    code, payload = json_cmd(
        blank_db,
        capsys,
        "standard-star extinction --filter V --instrument cam-1 --night 2027-03-01",
    )
    assert code == 0 and payload["extinction_milli_per_airmass"] == 150
    assert payload["zero_point_milli"] == 200
    code, _payload = json_cmd(
        blank_db,
        capsys,
        "standard-star zero-point --filter B --instrument cam-1 --night 2027-03-01",
    )
    assert code == 1
    # Bulk ingest with one bad row exits 1 and rolls back.
    path = tmp_path / "points.csv"
    path.write_text(
        "target,observed_at,filter,magnitude,uncertainty,instrument,exposure_id,quality,airmass\n"
        "var-1,2027-03-02T01:00:00Z,V,12.600,0.020,cam-1,,good,\n"
        "var-1,2027-03-02T02:00:00Z,V,oops,0.020,cam-1,,good,\n"
    )
    code, payload = json_cmd(blank_db, capsys, f"photometry ingest {path}")
    assert code == 1 and payload["applied"] == 0 and payload["failed"] == 1
    code, payload = json_cmd(blank_db, capsys, f"photometry ingest {path} --skip-invalid")
    assert code == 1 and payload["applied"] == 1
    code, payload = json_cmd(blank_db, capsys, "photometry list --target var-1")
    assert code == 0 and payload["total"] == 2


def test_lightcurve_cli_flow(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _setup(blank_db, capsys)
    for index in range(12):
        magnitude = 12.0 + (0.3 if index % 2 else -0.3)
        command = (
            f"photometry record --target var-1 --at 2027-03-{2 + index // 2:02d}T"
            f"{(index % 2) * 12:02d}:00:00Z --filter V --magnitude {magnitude:.3f} "
            "--uncertainty 0.020 --instrument cam-1"
        )
        assert run_cmd(blank_db, command, capsys=capsys) == 0, command
    code, payload = json_cmd(blank_db, capsys, "lightcurve stats --target var-1 --filter V")
    assert code == 0 and payload["observation_count"] == 13
    code, payload = json_cmd(
        blank_db,
        capsys,
        "lightcurve period --target var-1 --filter V --min-period-days 0.5 --max-period-days 5",
    )
    assert code == 0 and payload["records"]
    code, payload = json_cmd(
        blank_db, capsys, "lightcurve phase --target var-1 --filter V --period-days 1"
    )
    assert code == 0 and payload["total"] == 10
    code, payload = json_cmd(blank_db, capsys, "lightcurve classify --target var-1 --filter V")
    assert code == 0 and payload["classification"] in ("periodic", "eclipsing", "irregular")
    for stamp in ("2027-03-01T00:00:00Z", "2027-03-03T12:01:00Z"):
        command = (
            f"lightcurve eclipse-record --target var-1 --at {stamp} "
            "--uncertainty-seconds 60 --depth 1.000 --instrument cam-1"
        )
        assert run_cmd(blank_db, command, capsys=capsys) == 0, command
    code, payload = json_cmd(
        blank_db,
        capsys,
        "lightcurve eclipse-oc --target var-1 --period-days 2.5 " "--epoch-at 2027-03-01T00:00:00Z",
    )
    assert code == 0
    assert [record["oc_seconds"] for record in payload["records"]] == [0, 60]
    code, payload = json_cmd(
        blank_db,
        capsys,
        "lightcurve eclipse-refine --target var-1 --period-days 2.5 "
        "--epoch-at 2027-03-01T00:00:00Z",
    )
    assert code == 0 and payload["suggested_period_micro_days"] == 2_500_694
    code, payload = json_cmd(blank_db, capsys, "lightcurve eclipse-list --target var-1")
    assert code == 0 and payload["total"] == 2


def test_standard_star_cli_registry(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _setup(blank_db, capsys)
    code, payload = json_cmd(blank_db, capsys, "standard-star show std-a")
    assert code == 0 and payload["status"] == "active"
    code, payload = json_cmd(blank_db, capsys, "standard-star list --target std-1")
    assert code == 0 and payload["total"] == 1
    code, payload = json_cmd(blank_db, capsys, "standard-star magnitude-list --standard std-a")
    assert code == 0 and payload["total"] == 1
    assert run_cmd(blank_db, "standard-star status std-a retired", capsys=capsys) == 0
    # Retired standards anchor nothing: zero-point goes partial.
    code, payload = json_cmd(
        blank_db,
        capsys,
        "standard-star zero-point --filter V --instrument cam-1 --night 2027-03-01",
    )
    assert code == 1 and payload["ok"] is False
