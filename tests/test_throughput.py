"""Throughput measurements, trend drift, and the exposure calculator.

Hand-computed expectations: V throughput 5000 -> 4500 bps is a delta
of -500 bps and a relative drift of -1000 bps. In the calculator, a
magnitude-20 source at 5000 bps throughput with the default reference
flux gives 0.5 e/s, so with no sky or detector noise SNR 10 needs
exactly 200 s (SNR = sqrt(0.5 t)) and 199 s gives 9.975. Sky
brightness 21.5 mag/arcsec^2 at 0.5 arcsec pixels and 5000 bps is
31 milli-e/s/pixel.
"""

from astrovault import exposure_calc, throughput
from astrovault.detector_snr import exposure_snr
from astrovault.errors import ConflictError, StateError, ValidationError
from astrovault.store import Store
from tests.conftest import call_with, raises_code


def make_measurement(store: Store, **overrides: object) -> dict:
    defaults = {
        "instrument_code": "cam-1",
        "filter_name": "V",
        "measured_on": "2027-01-15",
        "throughput_bps": 5000,
        "zeropoint": "19.25",
        "extinction": "0.15",
    }
    return call_with(store, throughput.record_throughput, defaults, overrides)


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
        exposure_calc.exposure_plan(
            site_store,
            instrument_code="cam-1",
            filter_name="V",
            magnitude="20",
            target_snr="10",
            sky_brightness="28",
            pixel_scale="0.5",
        )
    make_measurement(site_store)
    plan = exposure_calc.exposure_plan(
        site_store,
        instrument_code="cam-1",
        filter_name="V",
        magnitude="20",
        target_snr="10",
        sky_brightness="28",
        pixel_scale="0.5",
    )
    assert plan["required_seconds"] == 200
    assert plan["throughput_bps"] == 5000
    assert plan["throughput_measured_on"] == "2027-01-15"
    assert plan["measured_zeropoint_milli_mag"] == 19250
    assert plan["zeropoint_delta_milli_mag"] == 3
    # Extinction from the measurement at airmass 2: 0.15 * 2 = 0.3 mag.
    plan = exposure_calc.exposure_plan(
        site_store,
        instrument_code="cam-1",
        filter_name="V",
        magnitude="20",
        target_snr="10",
        sky_brightness="28",
        pixel_scale="0.5",
        airmass="2",
    )
    assert plan["extinction_milli_mag"] == 300
    assert plan["effective_magnitude"] == "20.3"
    assert isinstance(plan["required_seconds"], int)
    assert plan["required_seconds"] > 200
    with raises_code(ValidationError, "airmass_required"):
        exposure_calc.exposure_plan(
            site_store,
            instrument_code="cam-1",
            filter_name="V",
            magnitude="20",
            target_snr="10",
            sky_brightness="28",
            pixel_scale="0.5",
            extinction="0.2",
        )
