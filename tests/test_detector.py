"""Detector characterisation, acceptance, drift, and exposure SNR."""

import math

from astrovault import detector, detector_reports
from astrovault.detector_snr import exposure_snr
from astrovault.errors import NotFoundError, StateError, ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, call_with, raises_code

RECORD = {
    "code": "det-2027a",
    "instrument_code": "cam-1",
    "measured_on": "2027-01-15",
    "gain": "1.25",
    "read_noise": "4.5",
    "dark_current": "0.02",
    "full_well_electrons": 100_000,
    "linearity_deviation_bps": 40,
    "bad_pixel_count": 1000,
    "total_pixel_count": 16_000_000,
}


def make_record(store: Store, code: str | None = None, **overrides: object) -> dict:
    if code is not None:
        overrides["code"] = code
    return call_with(store, detector.create_characterisation, RECORD, overrides)


def test_create_exact_units_and_listing(assets: Store) -> None:
    row = make_record(assets)
    assert row["status"] == "draft"
    assert row["gain_milli"] == 1250 and row["gain"] == "1.25"
    assert row["read_noise_milli"] == 4500 and row["dark_current_micro"] == 20_000
    assert row["dark_current"] == "0.02"
    # 1000 / 16,000,000 = 0.625 bps -> 1 bp half-even? 1000*10000/16e6=0.625 -> 1.
    assert row["bad_pixel_bps"] == 1
    rows, total = detector.list_characterisations(assets, instrument_code="cam-1")
    assert total == 1 and rows[0]["code"] == "det-2027a"
    with raises_code(ValidationError, "bad_pixels_exceed_total"):
        make_record(assets, "det-x", bad_pixel_count=20_000_000)
    with raises_code(NotFoundError, "instrument_not_found"):
        make_record(assets, "det-y", instrument_code="ghost-1")
    with raises_code(ValidationError, "fractional_micro"):
        make_record(assets, "det-z", dark_current="0.0000001")


def test_acceptance_pass_fail_and_criteria_override(assets: Store) -> None:
    make_record(assets)
    evaluation = detector_reports.evaluate_characterisation(assets, "det-2027a")
    assert evaluation["passed"] is True and evaluation["failed_checks"] == []
    accepted = detector_reports.accept_characterisation(assets, actor=ACTOR, code="det-2027a")
    assert accepted["status"] == "accepted"
    with raises_code(StateError, "detector_already_accepted"):
        detector_reports.accept_characterisation(assets, actor=ACTOR, code="det-2027a")
    # Noisy, dark, nonlinear, small well, many bad pixels: every check fails.
    make_record(
        assets,
        "det-bad",
        read_noise="20",
        dark_current="1",
        linearity_deviation_bps=500,
        full_well_electrons=1000,
        bad_pixel_count=1_600_000,
    )
    evaluation = detector_reports.evaluate_characterisation(assets, "det-bad")
    assert evaluation["passed"] is False
    assert set(evaluation["failed_checks"]) == {
        "read_noise_milli",
        "dark_current_micro",
        "linearity_deviation_bps",
        "bad_pixel_bps",
        "full_well_electrons",
    }
    with raises_code(StateError, "detector_acceptance_failed"):
        detector_reports.accept_characterisation(assets, actor=ACTOR, code="det-bad")
    assert detector.get_characterisation(assets, "det-bad")["status"] == "draft"
    # Relaxed criteria accept the same record.
    relaxed = detector.AcceptanceCriteria(
        max_read_noise_milli=25_000,
        max_dark_current_micro=2_000_000,
        max_linearity_bps=1000,
        max_bad_pixel_bps=2000,
        min_full_well_electrons=500,
    )
    assert (
        detector_reports.accept_characterisation(
            assets, actor=ACTOR, code="det-bad", criteria=relaxed
        )["status"]
        == "accepted"
    )
    # Unknown array size: bad-pixel check unknown, not failed.
    make_record(assets, "det-unknown", total_pixel_count=None, measured_on="2027-02-01")
    evaluation = detector_reports.evaluate_characterisation(assets, "det-unknown")
    assert evaluation["passed"] is True
    assert evaluation["unknown_checks"] == ["bad_pixel_bps"]


def test_drift_against_previous_accepted(assets: Store) -> None:
    make_record(assets)
    assert detector_reports.drift_report(assets, "det-2027a")["previous_code"] is None
    detector_reports.accept_characterisation(assets, actor=ACTOR, code="det-2027a")
    # Gain 1.25 -> 1.375 (+10% = 1000 bps); read noise 4.5 -> 4.05 (-10%);
    # dark 0.02 -> 0.03 (+50% = 5000 bps); full well unchanged.
    make_record(
        assets,
        "det-2027b",
        measured_on="2027-06-15",
        gain="1.375",
        read_noise="4.05",
        dark_current="0.03",
        bad_pixel_count=2000,
    )
    drift = detector_reports.drift_report(assets, "det-2027b")
    assert drift["previous_code"] == "det-2027a"
    metrics = drift["metrics"]
    assert metrics["gain_milli"]["drift_bps"] == 1000
    assert metrics["read_noise_milli"]["drift_bps"] == -1000
    assert metrics["dark_current_micro"]["drift_bps"] == 5000
    assert metrics["full_well_electrons"]["drift_bps"] == 0
    assert metrics["bad_pixel_count"]["delta"] == 1000
    assert metrics["bad_pixel_count"]["drift_bps"] == 10_000
    # A draft is never the previous accepted record.
    make_record(assets, "det-2027c", measured_on="2027-07-01")
    assert detector_reports.drift_report(assets, "det-2027c")["previous_code"] == "det-2027a"


def test_snr_hand_computed() -> None:
    # S = 1000 e/s * 10 s = 10,000 e-; sky 10 e/s/pix * 10 s * 10 pix
    # = 1,000; dark 1 e/s/pix * 10 * 10 = 100; read var 10 * 3^2 = 90.
    # Variance 11,190; SNR = 10000/sqrt(11190) = 94.5333...
    result = exposure_snr(
        magnitude_milli=0,
        exposure_milliseconds=10_000,
        throughput_bps=10_000,
        reference_flux_e_per_s=1000,
        sky_milli_e_per_s_per_pixel=10_000,
        dark_micro_e_per_s_per_pixel=1_000_000,
        read_noise_milli_e=3000,
        aperture_pixels=10,
    )
    assert result["signal_milli_electrons"] == 10_000_000
    assert result["sky_milli_electrons"] == 1_000_000
    assert result["dark_milli_electrons"] == 100_000
    assert result["read_noise_variance_milli"] == 90_000
    assert result["snr_milli"] == round(10_000 / math.sqrt(11_190) * 1000) == 94_533
    # Magnitude 5 is exactly 100x fainter than magnitude 0; noiseless
    # (source shot noise only) SNR = sqrt(S).
    faint = exposure_snr(
        magnitude_milli=5000,
        exposure_milliseconds=100_000,
        throughput_bps=10_000,
        reference_flux_e_per_s=1_000_000,
    )
    assert faint["signal_milli_electrons"] == 1_000_000_000  # 1e6 * 0.01 * 100 s
    assert faint["snr_milli"] == 1_000_000  # sqrt(1e6 e-) = 1000
    with raises_code(ValidationError, "out_of_range"):
        exposure_snr(magnitude_milli=0, exposure_milliseconds=0)
    with raises_code(ValidationError, "out_of_range"):
        exposure_snr(magnitude_milli=0, exposure_milliseconds=1000, throughput_bps=0)


def test_snr_for_characterisation_and_saturation(assets: Store) -> None:
    make_record(assets)
    result = detector_reports.snr_for_characterisation(
        assets,
        code="det-2027a",
        magnitude="15",
        exposure_seconds="600",
        throughput_bps=5000,
        sky_e_per_s_per_pixel="2",
        aperture_pixels=25,
    )
    # S = 1e8 * 10^-6 * 0.5 * 600 = 30,000 e-.
    assert result["signal_milli_electrons"] == 30_000_000
    assert result["saturated"] is False
    assert result["full_well_electrons"] == 100_000
    bright = detector_reports.snr_for_characterisation(
        assets, code="det-2027a", magnitude="0", exposure_seconds="600", aperture_pixels=1
    )
    assert bright["saturated"] is True
    with raises_code(NotFoundError, "detector_characterisation_not_found"):
        detector_reports.snr_for_characterisation(
            assets, code="ghost-1", magnitude="10", exposure_seconds="60"
        )
