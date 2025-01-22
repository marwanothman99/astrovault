"""Engineering edge branches and the migration 11 -> 12 upgrade."""

import io
from pathlib import Path

import pytest

from astrovault import detector, detector_reports, focus, instruments, telemetry, telemetry_ingest
from astrovault.errors import StateError, ValidationError
from astrovault.schema import LATEST_VERSION
from astrovault.store import Store
from tests.conftest import (
    ACTOR,
    make_instrument,
    make_site,
    make_telescope,
    raises_code,
    store_at_latest,
    store_at_schema,
    table_names,
)
from tests.test_detector import make_record
from tests.test_telemetry import make_channel, record


def test_migration_11_to_12_upgrade_preserves_data(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "upgrade.db"
    with store_at_schema(path, monkeypatch, 11) as store:
        assert store.schema_version() == 11
        make_site(store)
        make_telescope(store)
        make_instrument(store)
        assert "telemetry_channels" not in table_names(store)
    with store_at_latest(path, monkeypatch) as store:
        assert store.schema_version() == LATEST_VERSION
        assert {
            "telemetry_channels",
            "telemetry_readings",
            "alerts",
            "pointing_models",
            "pointing_observations",
            "focus_records",
            "detector_characterisations",
        } <= table_names(store)
        # Pre-upgrade registry rows survive and engineering works on them.
        channel = make_channel(store)
        assert channel["scope_code"] == "tel-1"
        assert record(store, "2027-03-01T20:00:00Z", "10")["value"] == "10"


def test_ingest_stdin_and_not_text(
    assets: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_channel(assets)
    monkeypatch.setattr(
        "sys.stdin",
        io.StringIO(
            "channel,recorded_at,value,quality\n" "dome-temp,2027-03-01T20:00:00Z,10,\n" "\n"
        ),
    )
    report = telemetry_ingest.ingest_readings(assets, actor=ACTOR, path="-", input_format="csv")
    assert report["applied"] == 1 and report["total"] == 1
    binary = tmp_path / "bad.csv"
    binary.write_bytes(b"\xff\xfe\x00bad")
    with raises_code(ValidationError, "ingest_not_text", 2):
        telemetry_ingest.ingest_readings(assets, actor=ACTOR, path=str(binary))


def test_ingest_row_shape_variants(assets: Store, tmp_path: Path) -> None:
    make_channel(assets)
    path = tmp_path / "rows.jsonl"
    path.write_text(
        "\n".join(
            [
                '{"channel": 3, "recorded_at": "2027-03-01T20:00:00Z", "value": "1"}',
                '{"channel": "dome-temp", "recorded_at": "2027-03-01T20:00:00Z",'
                ' "value_milli": "1000"}',
                '{"channel": "dome-temp", "recorded_at": "2027-03-01T20:00:00Z",'
                ' "value": "1", "quality": 3}',
                '{"channel": "dome-temp", "recorded_at": "2027-03-01T20:00:00Z"}',
            ]
        )
    )
    report = telemetry_ingest.ingest_readings(
        assets, actor=ACTOR, path=str(path), skip_invalid=True
    )
    assert report["failed"] == 4 and report["applied"] == 0
    codes = [failure["error"] for failure in report["failures"]]  # type: ignore[union-attr]
    assert codes == [
        "ingest_row_shape",
        "ingest_row_shape",
        "ingest_row_shape",
        "blank_field",
    ]


def test_detector_retired_instrument_and_zero_drift(assets: Store) -> None:
    make_record(assets, bad_pixel_count=0, linearity_deviation_bps=0)
    detector_reports.accept_characterisation(assets, actor=ACTOR, code="det-2027a")
    make_record(
        assets,
        "det-2027b",
        measured_on="2027-06-15",
        bad_pixel_count=5,
        linearity_deviation_bps=0,
    )
    metrics = detector_reports.drift_report(assets, "det-2027b")["metrics"]
    # From zero: drift undefined (None) when now nonzero, 0 when still zero.
    assert metrics["bad_pixel_count"]["drift_bps"] is None
    assert metrics["linearity_deviation_bps"]["drift_bps"] == 0
    result = detector_reports.snr_for_characterisation(
        assets,
        code="det-2027a",
        magnitude="10",
        exposure_seconds="60",
        reference_flux_e_per_s=1_000_000,
    )
    assert result["reference_flux_e_per_s"] == 1_000_000
    instruments.unmount_instrument(assets, actor=ACTOR, code="cam-1")
    instruments.set_instrument_status(assets, actor=ACTOR, code="cam-1", status="maintenance")
    instruments.set_instrument_status(assets, actor=ACTOR, code="cam-1", status="retired")
    with raises_code(StateError, "instrument_retired"):
        make_record(assets, "det-late", measured_on="2027-07-01")
    with raises_code(ValidationError, "out_of_range"):
        detector_reports.evaluate_characterisation(
            assets,
            "det-2027a",
            detector.AcceptanceCriteria(max_linearity_bps=20_000),
        )


def test_focus_without_instrument_and_constant_positions(assets: Store) -> None:
    row = focus.record_focus(
        assets,
        actor=ACTOR,
        telescope_code="tel-1",
        recorded_at="2027-03-01T20:00:00Z",
        temperature_c="10",
        focus_position=5000,
        fwhm_arcsec="1",
    )
    assert row["instrument_code"] is None and row["filter_name"] is None
    # Constant focus: slope 0, R^2 defined as 1 (residuals all zero).
    regression = focus.linear_regression([(0, 5000), (100, 5000), (200, 5000)])
    assert regression["slope"] == 0 and regression["r_squared"] == 1
    with raises_code(ValidationError, "blank_field"):
        telemetry.record_reading(
            assets,
            actor=ACTOR,
            channel_code="dome-temp",
            recorded_at="2027-03-01T20:00:00Z",
        )
