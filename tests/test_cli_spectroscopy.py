"""CLI end-to-end: lamp -> fit -> activate -> feature -> RV.
These tests drive the real command surface end to end --
create, seed, fit, activate, apply, drift, record, identify --
because flag spelling and exit codes are part of the product.
Partial answers are asserted with their payloads intact: a
drift report beyond tolerance must print the shifts and exit
one, not collapse into an error.  Permission cases run under
strict mode so the registry/scheduling split is verified,
not merely declared.
"""

from pathlib import Path

import pytest

from tests.conftest import json_cmd, run_cmd, run_json, run_strict

SETUP = (
    "instrument create spec-1 --name Spectrograph --kind spectrograph",
    "target create m31 --name Andromeda --object-type galaxy --ra-deg 10.68 --dec-deg 41.27",
    "config create cfg-spec --instrument spec-1 --name blue --kind spectroscopy " "--grating 1200g",
    "config activate cfg-spec",
)
MATCHES = " ".join(
    f"--match {pixel * 1000}:{4_000_000 + 1000 * pixel + pixel * pixel // 100}"
    for pixel in range(0, 4001, 1000)
)


def seed_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    for command in SETUP:
        assert run_cmd(db, command) == 0, command
    capsys.readouterr()


def test_lamp_cli_lifecycle_and_lines(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_cli(blank_db, capsys)
    code, lamp = json_cmd(
        blank_db,
        capsys,
        "lamp create thar-1 --instrument spec-1 --type ThAr --lifetime-hours 100 "
        "--status installed --installed-on 2027-01-15",
    )
    assert code == 0 and lamp["remaining_minutes"] == 6000
    code, usage = json_cmd(
        blank_db, capsys, "lamp usage-record thar-1 --at 2027-03-01T19:00:00Z --minutes 30"
    )
    assert code == 0 and usage["lamp_used_minutes"] == 30
    listing = run_json(blank_db, capsys, "lamp usage-list thar-1")
    assert listing["total"] == 1
    code, seeded = json_cmd(blank_db, capsys, "lamp seed-lines --type Ne")
    assert code == 0 and seeded["inserted"] == seeded["declared"] > 0
    code, seeded = json_cmd(blank_db, capsys, "lamp seed-lines --type Ne")
    assert code == 0 and seeded["inserted"] == 0
    catalogue = run_json(blank_db, capsys, "lamp catalogue --type He")
    assert catalogue["count"] == 25
    code, line = json_cmd(
        blank_db,
        capsys,
        "lamp line-add --type ThAr --wavelength-angstrom 4019.129 --species 'Th I' "
        "--intensity 5000",
    )
    assert code == 0 and line["source"] == "custom"
    line_id = line["id"]
    shown = run_json(blank_db, capsys, f"lamp line-show {line_id}")
    assert shown["species"] == "Th I"
    code, updated = json_cmd(blank_db, capsys, f"lamp line-update {line_id} --intensity 6000")
    assert code == 0 and updated["relative_intensity"] == 6000
    lines = run_json(blank_db, capsys, "lamp line-list --type ThAr")
    assert lines["total"] == 1
    assert run_cmd(blank_db, f"lamp line-delete {line_id}") == 0
    capsys.readouterr()
    assert run_cmd(blank_db, "lamp status thar-1 spare") == 0
    assert run_cmd(blank_db, "lamp update thar-1 --lifetime-hours 120") == 0
    shown = run_json(blank_db, capsys, "lamp show thar-1")
    assert shown["lifetime_minutes"] == 7200 and shown["status"] == "spare"
    listing = run_json(blank_db, capsys, "lamp list --type ThAr")
    assert listing["total"] == 1
    # Lowercase lamp type fails at argparse (exit 2 via SystemExit
    # is not used here; the domain choice is exercised elsewhere).


def test_wavesol_cli_fit_activate_drift(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_cli(blank_db, capsys)
    assert (
        run_cmd(
            blank_db,
            "lamp create thar-1 --instrument spec-1 --type ThAr --lifetime-hours 100 "
            "--status installed",
        )
        == 0
    )
    capsys.readouterr()
    code, fitted = json_cmd(
        blank_db,
        capsys,
        f"wavesol fit ws-1 --instrument spec-1 --config cfg-spec --lamp thar-1 "
        f"--degree 2 {MATCHES}",
    )
    assert code == 0 and fitted["rms_milli_angstrom"] == 0
    assert fitted["coefficients_nano"] == [4_000_000_000_000_000, 1_000_000_000_000, 10_000_000, 0]
    assert run_cmd(blank_db, "wavesol activate ws-1") == 0
    capsys.readouterr()
    active = run_json(blank_db, capsys, "wavesol active --instrument spec-1 --config cfg-spec")
    assert active["code"] == "ws-1"
    applied = run_json(blank_db, capsys, "wavesol apply ws-1 --pixel 1234")
    assert applied["wavelength_angstrom"] == "5249.228"
    inverse = run_json(blank_db, capsys, "wavesol inverse ws-1 --wavelength-angstrom 5249.228")
    assert abs(inverse["pixel_milli"] - 1_234_000) <= 2
    matches = run_json(blank_db, capsys, "wavesol matches ws-1")
    assert matches["total"] == 5
    # A shifted candidate drifts 250 mA: partial exit 1.
    code, _created = json_cmd(
        blank_db,
        capsys,
        "wavesol create ws-2 --instrument spec-1 --config cfg-spec --degree 2 "
        "--coeff0-nano 4000250000000000 --coeff1-nano 1000000000000 "
        "--coeff2-nano 10000000 --pixel-min-milli 0 --pixel-max-milli 4000000",
    )
    assert code == 0
    code, drift = json_cmd(blank_db, capsys, "wavesol drift ws-2")
    assert code == 1 and drift["max_abs_shift_milli_angstrom"] == 250
    code, drift = json_cmd(blank_db, capsys, "wavesol drift ws-2 --tolerance-milli-angstrom 300")
    assert code == 0 and drift["ok"] is True
    assert run_cmd(blank_db, "wavesol update ws-2 --notes candidate") == 0
    assert run_cmd(blank_db, "wavesol status ws-2 superseded") == 0
    capsys.readouterr()
    listing = run_json(blank_db, capsys, "wavesol list --instrument spec-1")
    assert listing["total"] == 2
    shown = run_json(blank_db, capsys, "wavesol show ws-2")
    assert shown["status"] == "superseded" and shown["notes"] == "candidate"


def test_feature_cli_analysis(blank_db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    seed_cli(blank_db, capsys)
    code, feature = json_cmd(
        blank_db,
        capsys,
        "feature record --target m31 --instrument spec-1 --at 2027-03-01T21:00:00Z "
        "--wavelength-angstrom 5001 --rest-wavelength-angstrom 5000 --kind emission "
        "--element '[O III]' --equivalent-width-angstrom -12.5 --fwhm-angstrom 2.25 "
        "--snr 18.5",
    )
    assert code == 0 and feature["redshift"] == "0.0002"
    feature_id = feature["id"]
    shown = run_json(blank_db, capsys, f"feature show {feature_id}")
    assert shown["velocity_m_s"] == "59958.492"
    listing = run_json(blank_db, capsys, "feature list --target m31 --kind emission")
    assert listing["total"] == 1
    identified = run_json(
        blank_db,
        capsys,
        "feature identify --wavelength-angstrom 7219.101 --assumed-redshift-micro 100000",
    )
    assert identified["candidates"][0]["species"] == "H-alpha"
    code, group = json_cmd(blank_db, capsys, "feature redshift --target m31")
    assert code == 0 and group["redshift_micro"] == 200
    doppler = run_json(blank_db, capsys, f"feature doppler {feature_id}")
    assert doppler["velocity_milli_m_s"] == 59_958_492
    code, recorded = json_cmd(
        blank_db, capsys, f"feature record-rv {feature_id} --uncertainty-m-s 25"
    )
    assert code == 0
    assert recorded["rv_observation"]["velocity_milli_m_s"] == 59_958_492
    code, updated = json_cmd(
        blank_db, capsys, f"feature update {feature_id} --snr 20 --notes revised"
    )
    assert code == 0 and updated["snr"] == "20"
    assert run_cmd(blank_db, f"feature delete {feature_id}") == 0
    capsys.readouterr()
    assert run_cmd(blank_db, f"feature show {feature_id}") == 1
    capsys.readouterr()


def test_spectroscopy_cli_strict_permissions(
    blank_db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    seed_cli(blank_db, capsys)
    assert run_cmd(blank_db, "actor create root --name Root --role admin", actor="root") == 0
    assert run_cmd(blank_db, "actor create op-1 --name Olive --role operator", actor="root") == 0
    assert run_cmd(blank_db, "actor create obs-1 --name Obs --role observer", actor="root") == 0
    capsys.readouterr()
    create = "lamp create thar-1 --instrument spec-1 --type ThAr --lifetime-hours 100"
    assert run_strict(blank_db, create, actor="obs-1") == 1
    assert "permission_denied" in capsys.readouterr().err
    assert run_strict(blank_db, create, actor="op-1") == 0
    capsys.readouterr()
    assert run_strict(blank_db, "lamp list", actor="obs-1") == 0
    capsys.readouterr()
    assert run_strict(blank_db, "feature list", actor="obs-1") == 0
    capsys.readouterr()
