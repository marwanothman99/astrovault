"""CLI end-to-end: telemetry, alert, pointing, focus, detector groups."""

from pathlib import Path

import pytest

from astrovault.schema import LATEST_VERSION
from tests.conftest import json_cmd, run_cmd


def test_engineering_cli_end_to_end(
    db: Path, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    code, channel = json_cmd(
        db,
        capsys,
        "telemetry create dome-temp --scope-type telescope --scope-code tel-1 "
        "--name Dome-temp --unit celsius --min-value -20 --max-value 40 "
        "--warn-high 25 --crit-high 30 --sampling-seconds 60",
    )
    assert code == 0 and channel["warn_high_milli"] == 25_000
    code, reading = json_cmd(
        db,
        capsys,
        "telemetry record --channel dome-temp --recorded-at 2027-03-01T20:00:00Z " "--value 31",
    )
    assert code == 0 and reading["breach_level"] == "crit"
    assert reading["quality"] == "suspect" and reading["alert_created"] is True
    alert_code = reading["alert_code"]
    code, alerts = json_cmd(db, capsys, "alert list --channel dome-temp --severity crit")
    assert code == 0 and alerts["total"] == 1
    code, acked = json_cmd(db, capsys, f"alert acknowledge {alert_code}")
    assert code == 0 and acked["status"] == "acknowledged"
    code, engaged = json_cmd(db, capsys, f"alert engage-interlock {alert_code} --interlock hold-1")
    assert code == 0 and engaged["interlock"]["status"] == "engaged"
    # Bulk ingest: one bad row -> exit 1, nothing applied by default.
    ingest = tmp_path / "readings.csv"
    ingest.write_text(
        "channel,recorded_at,value,quality\n"
        "dome-temp,2027-03-01T20:01:00Z,10,\n"
        "dome-temp,2027-03-01T20:02:00Z,999,\n"
    )
    code, report = json_cmd(db, capsys, f"telemetry ingest {ingest}")
    assert code == 1 and report["applied"] == 0 and report["failed"] == 1
    code, report = json_cmd(db, capsys, f"telemetry ingest {ingest} --skip-invalid")
    assert code == 1 and report["applied"] == 1
    code, agg = json_cmd(db, capsys, "telemetry aggregate --channel dome-temp")
    assert code == 0 and agg["count"] == 2 and agg["crit_breaches"] == 1
    code, latest = json_cmd(db, capsys, "telemetry latest --channel dome-temp")
    assert code == 0 and latest["records"][0]["value"] == "10"
    code, stale = json_cmd(db, capsys, "telemetry stale --as-of 2027-03-01T20:10:00Z")
    assert code == 1 and stale["stale_count"] == 1
    code, resolved = json_cmd(db, capsys, f"alert resolve {alert_code} --resolution cooled-down")
    assert code == 0 and resolved["status"] == "resolved"
    assert run_cmd(db, "telemetry show dome-temp", capsys=capsys) == 0
    assert run_cmd(db, "telemetry list --unit celsius", capsys=capsys) == 0
    assert run_cmd(db, "telemetry readings --channel dome-temp", capsys=capsys) == 0
    assert run_cmd(db, f"alert show {alert_code}", capsys=capsys) == 0


def test_pointing_focus_detector_cli(db: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, model = json_cmd(
        db,
        capsys,
        "pointing create pm-1 --telescope tel-1 --azimuth-offset 0.001 " "--flexure-sin 0.001",
    )
    assert code == 0 and model["version"] == 1
    assert run_cmd(db, "pointing activate pm-1", capsys=capsys) == 0
    code, active = json_cmd(db, capsys, "pointing active --telescope tel-1")
    assert code == 0 and active["code"] == "pm-1"
    code, obs = json_cmd(
        db,
        capsys,
        "pointing observe --model pm-1 --recorded-at 2027-03-01T20:00:00Z "
        "--commanded-alt 45 --commanded-az 180 --measured-alt 45.001 "
        "--measured-az 180 --target m31",
    )
    assert code == 0 and obs["residual_milli_arcsec"] == 3600
    code, report = json_cmd(db, capsys, "pointing report --model pm-1")
    assert code == 0 and report["accepted"] is True and report["rms_arcsec"] == "3.6"
    code, report = json_cmd(
        db, capsys, "pointing report --model pm-1 --acceptance-rms-milli-arcsec 1000"
    )
    assert code == 1 and report["accepted"] is False
    assert run_cmd(db, "pointing observations --model pm-1", capsys=capsys) == 0
    assert run_cmd(db, "pointing list --telescope tel-1", capsys=capsys) == 0
    assert run_cmd(db, "pointing show pm-1", capsys=capsys) == 0
    assert run_cmd(db, "pointing supersede pm-1", capsys=capsys) == 0

    for index, (temp, position) in enumerate([("0", 1000), ("10", 1100), ("20", 1200)]):
        code, row = json_cmd(
            db,
            capsys,
            f"focus record --telescope tel-1 --instrument cam-1 "
            f"--recorded-at 2027-03-01T2{index}:00:00Z --temperature-c {temp} "
            f"--focus-position {position} --fwhm-arcsec 1.25 --filter V",
        )
        assert code == 0 and row["focus_position"] == position
    code, regression = json_cmd(
        db,
        capsys,
        "focus regression --telescope tel-1 --predict-temperature-c 8.5",
    )
    assert code == 0 and regression["r_squared_bps"] == 10_000
    assert regression["prediction"]["predicted_focus_position"] == 1085
    assert run_cmd(db, "focus list --telescope tel-1", capsys=capsys) == 0

    code, record = json_cmd(
        db,
        capsys,
        "detector create det-1 --instrument cam-1 --measured-on 2027-01-15 "
        "--gain 1.25 --read-noise 4.5 --dark-current 0.02 "
        "--full-well-electrons 100000 --linearity-deviation-bps 40 "
        "--bad-pixel-count 1000 --total-pixel-count 16000000",
    )
    assert code == 0 and record["gain_milli"] == 1250
    code, evaluation = json_cmd(db, capsys, "detector evaluate det-1")
    assert code == 0 and evaluation["passed"] is True
    code, evaluation = json_cmd(db, capsys, "detector evaluate det-1 --max-read-noise-milli 1000")
    assert code == 1 and evaluation["failed_checks"] == ["read_noise_milli"]
    assert run_cmd(db, "detector accept det-1", capsys=capsys) == 0
    code, drift = json_cmd(db, capsys, "detector drift det-1")
    assert code == 0 and drift["previous_code"] is None
    code, snr = json_cmd(
        db,
        capsys,
        "detector snr det-1 --magnitude 15 --exposure-seconds 600 "
        "--aperture-pixels 25 --sky-e-per-s-per-pixel 2",
    )
    assert code == 0 and snr["signal_milli_electrons"] == 30_000_000
    assert run_cmd(db, "detector list --instrument cam-1", capsys=capsys) == 0
    assert run_cmd(db, "detector show det-1", capsys=capsys) == 0


def test_metrics_and_health_include_engineering(
    db: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    create = (
        "telemetry create dome-temp --scope-type site --scope-code cerro-alto "
        "--name Dome --unit celsius --min-value -20 --max-value 40 --crit-high 30"
    )
    assert run_cmd(db, create, capsys=capsys) == 0
    assert (
        run_cmd(
            db,
            "telemetry record --channel dome-temp --recorded-at 2027-03-01T20:00:00Z " "--value 31",
            capsys=capsys,
        )
        == 0
    )
    code, metrics = json_cmd(db, capsys, "metrics")
    assert code == 0
    assert metrics["engineering"]["open_alerts"] == 1
    assert metrics["engineering"]["unresolved_critical_alerts"] == 1
    assert metrics["by_status"]["telemetry_channel"] == {"active": 1}
    code, health = json_cmd(db, capsys, "health")
    assert code == 0 and health["schema_version"] == LATEST_VERSION
    assert health["counts"]["telemetry_readings"] == 1
    assert health["engineering"]["telemetry_readings"] == 1
