"""CLI end-to-end: astrometry, position, and crossmatch groups."""

from __future__ import annotations

from pathlib import Path

import pytest

from tests.conftest import json_cmd, run_cmd

SETUP = (
    "instrument create cam-1 --name AstrometryCam --kind imager",
    "target create pm-1 --name Mover --object-type star --ra-deg 150 --dec-deg -30 "
    "--catalogue field-a",
    "target create ref-1 --name Reference --object-type star --ra-deg 150.01 "
    "--dec-deg -29.99 --catalogue field-a",
    "astrometry create sol-1 --reference-catalogue Gaia-DR3 --centre-ra-deg 150 "
    "--centre-dec-deg -30 --reference-pixel-x 2048.5 --reference-pixel-y 2048.5 "
    "--plate-scale 0.25 --rotation 0 --rms 0.05 --matched-stars 120 "
    "--image-width 4096 --image-height 4096 --status active",
)


def _setup(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for command in SETUP:
        assert run_cmd(db, command, capsys=capsys) == 0, command


def _record_series(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    # East 250 mas/yr, north -120 mas/yr about 2015, quarterly
    # enough for parallax separation across 2018-2021.
    for index in range(16):
        epoch = 2018 + index * 0.25
        east = 0.05 + 0.25 * (epoch - 2020)
        north = -0.02 - 0.12 * (epoch - 2020)
        command = (
            f"position record --target pm-1 --epoch {epoch} "
            f"--ra-offset {east:.6f} --dec-offset {north:.6f} "
            "--uncertainty 0.01 --instrument cam-1 --method centroid "
            "--solution sol-1"
        )
        assert run_cmd(db, command, capsys=capsys) == 0, command


def test_astrometry_cli_flow(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _setup(blank_db, capsys)
    code, payload = json_cmd(blank_db, capsys, "astrometry show sol-1")
    assert code == 0 and payload["status"] == "active"
    assert payload["plate_scale_arcsec_per_pixel"] == "0.25"
    code, payload = json_cmd(
        blank_db, capsys, "astrometry pixel-to-sky sol-1 --x 2048.5 --y 2048.5"
    )
    assert code == 0 and payload["ra_deg"] == "150" and payload["active"] is True
    code, payload = json_cmd(
        blank_db, capsys, "astrometry sky-to-pixel sol-1 --ra-deg 150 --dec-deg -30"
    )
    assert code == 0 and payload["inside_image"] is True
    code, payload = json_cmd(blank_db, capsys, "astrometry footprint sol-1")
    assert code == 0 and len(payload["corners"]) == 4
    code, payload = json_cmd(
        blank_db,
        capsys,
        "astrometry convert --from equatorial --to galactic " "--lon-deg 266.405 --lat-deg -28.936",
    )
    assert code == 0 and abs(payload["to"]["latitude_microarcsec"]) < 36_000_000
    code, payload = json_cmd(
        blank_db, capsys, "astrometry precess --ra-deg 0 --dec-deg 0 --to-epoch 2050"
    )
    assert code == 0 and payload["output"]["ra_microarcsec"] > 0
    # Supersede then re-activate through the CLI.
    assert run_cmd(blank_db, "astrometry supersede sol-1", capsys=capsys) == 0
    code, _payload = json_cmd(blank_db, capsys, "astrometry active --exposure-id 1")
    assert code == 1  # exposure 1 does not exist: typed not-found
    assert run_cmd(blank_db, "astrometry activate sol-1", capsys=capsys) == 0
    code, payload = json_cmd(blank_db, capsys, "astrometry list --status active")
    assert code == 0 and payload["total"] == 1


def test_position_cli_flow(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _setup(blank_db, capsys)
    _record_series(blank_db, capsys)
    code, payload = json_cmd(blank_db, capsys, "position list --target pm-1")
    assert code == 0 and payload["total"] == 16
    code, payload = json_cmd(blank_db, capsys, "position show 1")
    assert code == 0 and payload["method"] == "centroid"
    code, payload = json_cmd(blank_db, capsys, "position pm-fit --target pm-1")
    assert code == 0 and payload["pm_ra_milli_arcsec_per_year"] == 250
    assert payload["pm_dec_milli_arcsec_per_year"] == -120
    code, payload = json_cmd(blank_db, capsys, "position predict --target pm-1 --epoch 2030")
    assert code == 0 and payload["extrapolated"] is True
    code, payload = json_cmd(blank_db, capsys, "position parallax-fit --target pm-1")
    assert code in (0, 1) and "parallax_milli_arcsec" in payload
    code, payload = json_cmd(
        blank_db, capsys, "position distance --parallax 0.01 --apparent-magnitude 12"
    )
    assert code == 0 and payload["distance_parsecs"] == "100"
    assert payload["absolute_magnitude"] == "7"
    # Condemn one measurement; the fit then reads fifteen.
    assert run_cmd(blank_db, "position update 1 --quality rejected", capsys=capsys) == 0
    code, payload = json_cmd(blank_db, capsys, "position pm-fit --target pm-1")
    assert code == 0 and payload["measurements"] == 15


def test_crossmatch_cli_flow(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _setup(blank_db, capsys)
    code, payload = json_cmd(
        blank_db,
        capsys,
        "crossmatch targets --left-catalogue field-a --right-catalogue field-a " "--radius 60",
    )
    assert code == 0 and len(payload["matches"]) == 2
    code, payload = json_cmd(
        blank_db,
        capsys,
        "crossmatch nearest --target pm-1 --right-catalogue field-a --radius 10",
    )
    assert code == 1 and payload["ok"] is False
    assert payload["nearest"]["right"] == "ref-1"
    code, payload = json_cmd(
        blank_db,
        capsys,
        "crossmatch targets --left-targets pm-1 --right-targets ref-1 --radius 60",
    )
    assert code == 0 and payload["matches"][0]["nearest"] is True
