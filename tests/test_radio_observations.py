"""Radio observations, radiometer sensitivity, spectral lines.

Hand-computed anchors: SEFD 100 Jy over 100 MHz for 60 minutes
in two polarisations gives ``100 / sqrt(2 * 1e8 * 3600)`` Jy =
117.85 micro-Jy, rounding to 118. A 100 micro-Jy target at the
same SEFD and bandwidth needs exactly 5000 seconds. A line
resting at 1500 MHz observed at 1000 MHz has z = 0.5 and
radio-convention velocity c/3.
"""

from __future__ import annotations

import math

from astrovault import radio_observations, radio_sensitivity
from astrovault.errors import NotFoundError, StateError, ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, factory, make_target, raises_code
from tests.test_radio_arrays import seed_triangle

make_observation = factory(
    radio_observations.create_observation,
    {
        "code": "obs-1",
        "array_code": "array-1",
        "target_code": "m31",
        "integration_minutes": 60,
        "starts_at": "2027-03-01T20:00:00Z",
        "ends_at": "2027-03-01T22:00:00Z",
        "frequency_mhz": "1420.406",
        "bandwidth_mhz": "100",
        "sefd_jy": "100",
    },
)


def seed_observation(store: Store) -> dict:
    seed_triangle(store)
    make_target(store)
    return make_observation(store)


def test_create_observation_band_and_rms(radio_store: Store) -> None:
    row = seed_observation(radio_store)
    assert row["frequency_milli_mhz"] == 1_420_406
    assert row["band_low_doubled_milli_mhz"] == 2 * 1_420_406 - 100_000
    assert row["band_low_mhz"] == "1370.406" and row["band_high_mhz"] == "1470.406"
    expected = round(100 / math.sqrt(2 * 100_000_000 * 3600) * 1_000_000)
    assert expected == 118 and row["rms_micro_jy"] == 118
    assert row["status"] == "scheduled" and row["run_code"] is None


def test_observation_without_sefd_has_null_rms(radio_store: Store) -> None:
    seed_triangle(radio_store)
    make_target(radio_store)
    row = make_observation(radio_store, sefd_jy=None, bandwidth_mhz=None, bandwidth_milli_mhz=1)
    assert row["sefd_jy"] is None and row["rms_micro_jy"] is None
    # A 1 kHz bandwidth puts both edges on a half milli-MHz.
    assert row["band_low_mhz"] == "1420.4055"
    assert row["band_high_mhz"] == "1420.4065"


def test_observation_refusals(radio_store: Store) -> None:
    seed_triangle(radio_store)
    make_target(radio_store)
    with raises_code(ValidationError, "bandwidth_too_wide", 2):
        make_observation(radio_store, bandwidth_mhz="3000")
    with raises_code(ValidationError, "integration_exceeds_window", 2):
        make_observation(radio_store, integration_minutes=121)
    with raises_code(ValidationError, "invalid_choice", 2):
        make_observation(radio_store, polarisations=3)
    with raises_code(NotFoundError, "antenna_array_not_found", 1):
        make_observation(radio_store, array_code="ghost")
    with raises_code(NotFoundError, "target_not_found", 1):
        make_observation(radio_store, target_code="ghost")
    with raises_code(NotFoundError, "observing_run_not_found", 1):
        make_observation(radio_store, run_code="ghost")


def test_observation_lifecycle_and_update(radio_store: Store) -> None:
    seed_observation(radio_store)
    for status in ("observing", "failed", "scheduled", "observing", "completed"):
        row = radio_observations.set_observation_status(
            radio_store, actor=ACTOR, code="obs-1", status=status
        )
        assert row["status"] == status
    with raises_code(StateError, "invalid_transition", 1):
        radio_observations.set_observation_status(
            radio_store, actor=ACTOR, code="obs-1", status="scheduled"
        )
    row = radio_observations.update_observation(
        radio_store, actor=ACTOR, code="obs-1", clear_sefd=True, notes="done"
    )
    assert row["rms_micro_jy"] is None and row["notes"] == "done"
    with raises_code(ValidationError, "integration_exceeds_window", 2):
        radio_observations.update_observation(
            radio_store, actor=ACTOR, code="obs-1", ends_at="2027-03-01T20:30:00Z"
        )
    with raises_code(ValidationError, "bandwidth_too_wide", 2):
        radio_observations.update_observation(
            radio_store, actor=ACTOR, code="obs-1", frequency_mhz="40"
        )
    rows, total = radio_observations.list_observations(
        radio_store, array_code="array-1", target_code="m31"
    )
    assert total == 1 and rows[0]["code"] == "obs-1"


def test_sensitivity_calculator_and_inverse() -> None:
    report = radio_sensitivity.sensitivity_report(
        integration_minutes=60,
        sefd_jy="100",
        bandwidth_mhz="100",
        target_rms_micro_jy=100,
    )
    assert report["rms_micro_jy"] == 118
    assert report["required_integration_milli_seconds"] == 5_000_000
    assert report["required_integration_seconds"] == "5000"
    assert report["required_integration_minutes"] == "84"
    # Inverse check: 84 whole minutes beats the 100 micro-Jy target.
    achieved = radio_sensitivity.rms_micro_jy(
        sefd_milli_jy=100_000,
        bandwidth_milli_mhz=100_000,
        integration_minutes=84,
        polarisations=2,
    )
    assert achieved <= 100
    target_only = radio_sensitivity.sensitivity_report(
        sefd_milli_jy=100_000, bandwidth_milli_mhz=100_000, target_rms_micro_jy=100
    )
    assert "rms_micro_jy" not in target_only
    with raises_code(ValidationError, "blank_field", 2):
        radio_sensitivity.sensitivity_report(sefd_jy="100", bandwidth_mhz="100")
    with raises_code(ValidationError, "invalid_choice", 2):
        radio_sensitivity.sensitivity_report(
            integration_minutes=60, polarisations=4, sefd_jy="100", bandwidth_mhz="100"
        )


def test_spectral_line_redshift_velocity_resolution() -> None:
    report = radio_sensitivity.line_report(
        rest_frequency_mhz="1500",
        observed_frequency_mhz="1000",
        channel_width_mhz="1",
    )
    assert report["redshift_micro"] == 500_000 and report["redshift"] == "0.5"
    assert report["velocity_milli_km_s"] == round(299_792_458 / 3)
    assert report["velocity_resolution_milli_km_s"] == 299_792
    blueshift = radio_sensitivity.line_report(
        rest_frequency_milli_mhz=1_420_406, observed_frequency_milli_mhz=1_421_406
    )
    assert int(blueshift["redshift_micro"]) < 0  # type: ignore[arg-type]
    assert int(blueshift["velocity_milli_km_s"]) < 0  # type: ignore[arg-type]
    with raises_code(ValidationError, "out_of_range", 2):
        radio_sensitivity.line_report(rest_frequency_mhz="0", observed_frequency_mhz="1")
