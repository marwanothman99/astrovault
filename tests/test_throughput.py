"""Throughput measurements, trend drift, and the exposure calculator.

Hand-computed expectations: V throughput 5000 -> 4500 bps is a delta
of -500 bps and a relative drift of -1000 bps. In the calculator, a
magnitude-20 source at 5000 bps throughput with the default reference
flux gives 0.5 e/s, so with no sky or detector noise SNR 10 needs
exactly 200 s (SNR = sqrt(0.5 t)) and 199 s gives 9.975. Sky
brightness 21.5 mag/arcsec^2 at 0.5 arcsec pixels and 5000 bps is
31 milli-e/s/pixel.

The recovery test pins the trend to the latest pair only: 5000 to
4400 bps declines, then 4950 bps drifts +1250 bps against 4400 and
the report passes again. Drift rounding is half-to-even at the
exact half (32 to 33 bps is +312, not +313). An explicit
throughput override needs no measurement row and leaves the
measured-zeropoint fields null; halving throughput from 5000 to
2500 bps doubles the source-only exposure from 200 to 400 s.
"""

from astrovault import exposure_calc, throughput
from astrovault.detector_snr import exposure_snr
from astrovault.errors import ConflictError, StateError, ValidationError
from astrovault.store import Store
from tests.conftest import factory, raises_code

make_measurement = factory(
    throughput.record_throughput,
    {
        "instrument_code": "cam-1",
        "filter_name": "V",
        "measured_on": "2027-01-15",
        "throughput_bps": 5000,
        "zeropoint": "19.25",
        "extinction": "0.15",
    },
)


PLAN_DEFAULTS = {
    "instrument_code": "cam-1",
    "filter_name": "V",
    "magnitude": "20",
    "target_snr": "10",
    "sky_brightness": "28",
    "pixel_scale": "0.5",
}


def make_plan(store: Store, **overrides: object) -> dict:
    return exposure_calc.exposure_plan(store, **{**PLAN_DEFAULTS, **overrides})  # type: ignore[arg-type]


def test_throughput_record_drift_and_trend(site_store: Store) -> None:
    first = make_measurement(site_store)
    assert first["drift_bps"] is None and first["zeropoint"] == "19.25"
    second = make_measurement(
        site_store, measured_on="2027-02-15", throughput_bps=4500, zeropoint="19.14"
    )
    assert second["delta_throughput_bps"] == -500
    assert second["drift_bps"] == -1000
    assert second["zeropoint_delta_milli_mag"] == -110
    assert second["days_since_previous"] == 31
    make_measurement(site_store, filter_name="R", throughput_bps=6000)
    report = throughput.throughput_trend_report(site_store)
    assert report["ok"] is False and report["declining_pairs"] == 1
    assert report["pairs"] == 2
    records = report["records"]
    assert isinstance(records, list)
    assert records[0]["filter_name"] == "V" and records[0]["drift_bps"] == -1000
    assert records[1]["drift_bps"] is None
    # A tolerance at the decline itself passes (strictly worse fails).
    report = throughput.throughput_trend_report(site_store, max_decline_bps=1000)
    assert report["ok"] is True
    with raises_code(ConflictError, "throughput_measurement_exists"):
        make_measurement(site_store)
    listed, total = throughput.list_throughput(site_store, instrument_code="cam-1")
    assert total == 3
    shown = throughput.get_throughput(site_store, int(second["id"]))
    assert shown["drift_bps"] == -1000


def test_exposure_calculator_hand_computed_and_inverse() -> None:
    assert (
        exposure_calc.sky_rate_milli_e_per_s_per_pixel(
            sky_brightness_milli_mag_per_arcsec2=21500,
            pixel_scale_milli_arcsec=500,
            throughput_bps=5000,
        )
        == 31
    )
    plan = exposure_calc.required_exposure(
        target_snr_milli=10_000,
        magnitude_milli=20_000,
        throughput_bps=5000,
        sky_brightness_milli_mag_per_arcsec2=28_000,
        pixel_scale_milli_arcsec=500,
    )
    assert plan["required_seconds"] == 200
    assert plan["signal_milli_e_per_s"] == 500
    assert plan["snr_at_required_milli"] == 10_000
    assert plan["snr_one_second_less_milli"] == 9975
    # Inverse check with sky, dark, and read noise in the aperture:
    # the returned seconds reach the target, one second less does not,
    # judged by the independent detector SNR function.
    plan = exposure_calc.required_exposure(
        target_snr_milli=20_000,
        magnitude_milli=18_000,
        throughput_bps=4500,
        sky_brightness_milli_mag_per_arcsec2=21_500,
        pixel_scale_milli_arcsec=500,
        read_noise_milli_e=3000,
        dark_micro_e_per_s_per_pixel=10_000,
        aperture_pixels=25,
    )
    required = plan["required_seconds"]
    assert isinstance(required, int) and required == 236

    def snr(seconds: int) -> int:
        result = exposure_snr(
            magnitude_milli=18_000,
            exposure_milliseconds=seconds * 1000,
            throughput_bps=4500,
            sky_milli_e_per_s_per_pixel=int(plan["sky_milli_e_per_s_per_pixel"]),  # type: ignore[arg-type]
            dark_micro_e_per_s_per_pixel=10_000,
            read_noise_milli_e=3000,
            aperture_pixels=25,
        )
        return int(result["snr_milli"])  # type: ignore[arg-type]

    assert snr(required) >= 20_000
    assert snr(required - 1) < 20_000


def test_exposure_unreachable_and_saturation() -> None:
    with raises_code(StateError, "snr_unreachable", exit_code=1):
        exposure_calc.required_exposure(
            target_snr_milli=100_000,
            magnitude_milli=25_000,
            throughput_bps=5000,
            sky_brightness_milli_mag_per_arcsec2=21_500,
            pixel_scale_milli_arcsec=500,
        )
    with raises_code(StateError, "snr_unreachable_saturation"):
        exposure_calc.required_exposure(
            target_snr_milli=10_000,
            magnitude_milli=20_000,
            throughput_bps=5000,
            sky_brightness_milli_mag_per_arcsec2=28_000,
            pixel_scale_milli_arcsec=500,
            full_well_electrons=50,
        )
    with raises_code(ValidationError, "out_of_range", exit_code=2):
        exposure_calc.required_exposure(
            target_snr_milli=0,
            magnitude_milli=20_000,
            throughput_bps=5000,
            sky_brightness_milli_mag_per_arcsec2=21_500,
            pixel_scale_milli_arcsec=500,
        )


def test_exposure_plan_uses_measured_throughput(site_store: Store) -> None:
    with raises_code(StateError, "throughput_not_measured"):
        make_plan(site_store)
    make_measurement(site_store)
    plan = make_plan(site_store)
    assert plan["required_seconds"] == 200
    assert plan["throughput_bps"] == 5000
    assert plan["throughput_measured_on"] == "2027-01-15"
    assert plan["measured_zeropoint_milli_mag"] == 19250
    assert plan["zeropoint_delta_milli_mag"] == 3
    # Extinction from the measurement at airmass 2: 0.15 * 2 = 0.3 mag.
    plan = make_plan(site_store, airmass="2")
    assert plan["extinction_milli_mag"] == 300
    assert plan["effective_magnitude"] == "20.3"
    assert isinstance(plan["required_seconds"], int)
    assert plan["required_seconds"] > 200
    with raises_code(ValidationError, "airmass_required"):
        make_plan(site_store, extinction="0.2")
    plan = make_plan(site_store, airmass="1.5", extinction="0.2")
    assert plan["extinction_milli_mag"] == 300


def test_throughput_trend_recovers_after_recoating(site_store: Store) -> None:
    # Three V measurements: 5000 -> 4400 bps is a -1200 bps drift
    # (declining), then a recoat-era 4950 bps measurement drifts
    # +1250 bps against 4400, so the trend judges only the latest
    # pair and passes again.
    make_measurement(site_store, measured_on="2027-01-15", throughput_bps=5000)
    make_measurement(site_store, measured_on="2027-06-15", throughput_bps=4400, zeropoint="19.12")
    declining = throughput.throughput_trend_report(site_store, filter_name="V")
    assert declining["ok"] is False and declining["declining_pairs"] == 1
    recovered_row = make_measurement(
        site_store, measured_on="2027-09-15", throughput_bps=4950, zeropoint="19.24"
    )
    assert recovered_row["delta_throughput_bps"] == 550
    assert recovered_row["drift_bps"] == 1250
    assert recovered_row["days_since_previous"] == 92
    report = throughput.throughput_trend_report(site_store, filter_name="V")
    assert report["ok"] is True and report["declining_pairs"] == 0
    records = report["records"]
    assert isinstance(records, list) and len(records) == 1
    assert records[0]["previous_measured_on"] == "2027-06-15"
    assert records[0]["previous_throughput_bps"] == 4400
    assert records[0]["decline_exceeds_tolerance"] is False
    # A filter with no measurements is an empty, passing trend.
    empty = throughput.throughput_trend_report(site_store, filter_name="B")
    assert empty["ok"] is True and empty["pairs"] == 0
    assert empty["records"] == []


def test_drift_bps_rounds_half_to_even() -> None:
    # Relative drift is round-half-even: 16 -> 17 bps is +625 exactly,
    # 32 -> 33 is +312.5 and rounds to the even 312, while 32 -> 31
    # is -312.5 and rounds to -312, never away from zero.
    assert throughput.drift_bps(16, 17) == 625
    assert throughput.drift_bps(32, 33) == 312
    assert throughput.drift_bps(32, 31) == -312
    assert throughput.drift_bps(5000, 5000) == 0
    assert throughput.drift_bps(4000, 5000) == 2500


def test_exposure_plan_explicit_throughput_without_measurement(site_store: Store) -> None:
    # An explicit throughput override needs no measurement row; the
    # measured-zeropoint fields stay null rather than inventing data.
    plan = make_plan(site_store, throughput_bps=5000)
    assert plan["required_seconds"] == 200
    assert plan["throughput_measured_on"] is None
    assert plan["measured_zeropoint_milli_mag"] is None
    assert plan["zeropoint_delta_milli_mag"] is None
    assert plan["detector_code"] is None
    # Halving the throughput doubles the source-only exposure: the
    # signal rate halves, so SNR 10 needs 400 s instead of 200 s.
    slower = make_plan(site_store, throughput_bps=2500)
    assert slower["required_seconds"] == 400
    assert slower["signal_milli_e_per_s"] == 250
    # Airmass without any extinction source is refused, not assumed.
    with raises_code(ValidationError, "extinction_unknown"):
        make_plan(site_store, throughput_bps=5000, airmass="1.2")
    with raises_code(ValidationError, "out_of_range"):
        make_plan(site_store, throughput_bps=0)
