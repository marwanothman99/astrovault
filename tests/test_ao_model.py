"""AO performance model: Maréchal values, inverse, RSS, fitting scaling.

Expected values are hand-computed from the definitions, not read
back through the code under test: exp(-(2*pi*100/1000)**2) is
exp(-0.39478) = 0.6738; the residual for 50% Strehl at 1650 nm is
1650/(2*pi)*sqrt(ln 2) = 218.6 nm, floored to 218; a 30-40-0-0-0
budget root-sum-squares to exactly 50; quadrupling actuators scales
fitting error by 4**(-5/12) = 0.5612.

Table-driven cases pin the model across bands and ratios so a
refactor of the arithmetic cannot drift the values unnoticed; each
expected number was computed from the definitions independently of
the implementation under test.

Endpoint cases pin zero residual and full Strehl exactly.
"""

from __future__ import annotations

import math

from astrovault import ao_model
from astrovault.errors import ValidationError
from tests.conftest import raises_code

TERMS = {"fitting": 30, "temporal": 40, "measurement": 0, "aliasing": 0, "anisoplanatism": 0}


def _terms(**overrides: int) -> dict[str, int]:
    return {**TERMS, **overrides}


def test_marechal_known_values() -> None:
    assert ao_model.predicted_strehl_bps(0, 1650) == 10_000
    assert ao_model.predicted_strehl_bps(100, 1000) == 6738
    assert ao_model.predicted_strehl_bps(150, 1650) == 7216
    assert ao_model.predicted_strehl_bps(300, 2200) == 4799
    assert ao_model.predicted_strehl_bps(80, 550) == 4338
    # A residual equal to the wavelength leaves no coherent core.
    assert ao_model.predicted_strehl_bps(1650, 1650) == 0
    expected = round(math.exp(-((2 * math.pi * 123 / 1650) ** 2)) * 10_000)
    assert ao_model.predicted_strehl_bps(123, 1650) == expected


def test_marechal_reliability_boundary() -> None:
    assert ao_model.marechal_reliable(330, 1650) is True
    assert ao_model.marechal_reliable(331, 1650) is False
    report = ao_model.predict_report(residual_rms_nm=400, wavelength_nm=1650)
    assert report["marechal_reliable"] is False
    assert report["predicted_strehl_percent"] == "9.83"
    assert "Marechal" in str(report["approximation"])


def test_required_residual_inverse() -> None:
    assert ao_model.required_residual_nm(5000, 1650) == 218
    assert ao_model.required_residual_nm(8000, 1650) == 124
    assert ao_model.required_residual_nm(10_000, 1650) == 0
    # The floored residual reaches the target; one nanometre more
    # of residual falls below it, at both stated targets.
    assert ao_model.predicted_strehl_bps(218, 1650) >= 5000
    assert ao_model.predicted_strehl_bps(219, 1650) < 5000
    assert ao_model.predicted_strehl_bps(124, 1650) >= 8000
    assert ao_model.predicted_strehl_bps(125, 1650) < 8000
    report = ao_model.required_residual_report(wavelength_nm=1650, target_strehl_percent="50")
    assert report["target_strehl_bps"] == 5000
    assert report["required_residual_rms_nm"] == 218
    assert report["predicted_strehl_bps_at_required"] == 5020
    by_bps = ao_model.required_residual_report(wavelength_nm=1650, target_strehl_bps=8000)
    assert by_bps["required_residual_rms_nm"] == 124
    assert by_bps["target_strehl_percent"] == "80"


def test_required_residual_refusals() -> None:
    with raises_code(ValidationError, "out_of_range", 2):
        ao_model.required_residual_nm(0, 1650)
    with raises_code(ValidationError, "blank_field", 2):
        ao_model.required_residual_report(wavelength_nm=1650)
    with raises_code(ValidationError, "unknown_quantity_field", 2):
        ao_model.required_residual_report(wavelength_nm=1650, sigma_nm=10)
    with raises_code(ValidationError, "ambiguous_quantity", 2):
        ao_model.required_residual_report(
            wavelength_nm=1650, target_strehl_percent="50", target_strehl_bps=5000
        )
    with raises_code(ValidationError, "fractional_bps", 2):
        ao_model.required_residual_report(wavelength_nm=1650, target_strehl_percent="50.001")


def test_rss_total_hand_computed() -> None:
    assert ao_model.rss_total_nm(_terms()) == 50
    # sqrt(5 * 10**2) = sqrt(500) = 22.36, nearest is 22.
    flat = {term: 10 for term in TERMS}
    assert ao_model.rss_total_nm(flat) == 22
    # sqrt(7**2 + 7**2) = sqrt(98) = 9.90, nearest is 10.
    assert ao_model.rss_total_nm(_terms(fitting=7, temporal=7)) == 10
    # sqrt(1 + 4 + 4) = 3 exactly.
    assert ao_model.rss_total_nm(_terms(fitting=1, temporal=2, measurement=2)) == 3
    assert ao_model.rss_total_nm(_terms(fitting=0, temporal=0)) == 0


def test_dominant_term_and_tie_break() -> None:
    assert ao_model.dominant_term(_terms()) == "temporal"
    assert ao_model.dominant_term(_terms(fitting=40)) == "fitting"
    assert ao_model.dominant_term(_terms(fitting=0, temporal=0, aliasing=5)) == "aliasing"


def test_fitting_error_scaling() -> None:
    assert ao_model.fitting_error_nm(200, 100, 400) == 112
    assert ao_model.fitting_error_nm(200, 100, 25) == 356
    assert ao_model.fitting_error_nm(200, 100, 100) == 200
    assert ao_model.fitting_error_nm(150, 1000, 4000) == 84
    report = ao_model.fitting_report(
        reference_fitting_nm=200,
        reference_actuators=100,
        actuators=400,
        wavelength_nm=1650,
    )
    assert report["fitting_nm"] == 112
    assert report["fitting_only_strehl_bps"] == ao_model.predicted_strehl_bps(112, 1650)
    bare = ao_model.fitting_report(reference_fitting_nm=200, reference_actuators=100, actuators=400)
    assert "wavelength_nm" not in bare


def test_model_bounds_refused() -> None:
    with raises_code(ValidationError, "out_of_range", 2):
        ao_model.predicted_strehl_bps(-1, 1650)
    with raises_code(ValidationError, "out_of_range", 2):
        ao_model.predicted_strehl_bps(100, 99)
    with raises_code(ValidationError, "invalid_integer", 2):
        ao_model.predict_report(wavelength_nm=1650)
    with raises_code(ValidationError, "out_of_range", 2):
        ao_model.fitting_error_nm(200, 0, 400)
    with raises_code(ValidationError, "out_of_range", 2):
        ao_model.rss_total_nm(_terms(fitting=100_001))


def test_marechal_table_across_bands() -> None:
    """Known values spanning visible to L band, each hand-checked.

    The pairs deliberately reuse Strehl outcomes at different
    residual/wavelength ratios (7216 bps at both 50/550 and 200/2200)
    because the model depends only on the ratio, and a regression
    that broke that invariance would show here first.
    """
    cases = [
        (50, 550, 7216),
        (60, 700, 7482),
        (75, 850, 7354),
        (90, 1250, 8149),
        (110, 1650, 8391),
        (130, 2200, 8712),
        (170, 1650, 6577),
        (200, 2200, 7216),
        (250, 3800, 8429),
        (40, 1000, 9388),
        (65, 1650, 9406),
        (95, 2200, 9290),
        (120, 850, 4553),
        (180, 1250, 4410),
        (220, 1650, 4957),
        (300, 3800, 7819),
    ]
    for residual_nm, wavelength_nm, expected_bps in cases:
        assert ao_model.predicted_strehl_bps(residual_nm, wavelength_nm) == expected_bps


def test_required_residual_table() -> None:
    """Inverse values floor, and each floored value meets its target."""
    cases = [
        (9000, 1650, 85, 9005),
        (7000, 2200, 209, 7003),
        (6000, 1250, 142, 6008),
        (4000, 850, 129, 4028),
        (9500, 2200, 79, 9504),
        (3000, 700, 122, 3014),
    ]
    for target_bps, wavelength_nm, expected_nm, achieved_bps in cases:
        required = ao_model.required_residual_nm(target_bps, wavelength_nm)
        assert required == expected_nm
        assert ao_model.predicted_strehl_bps(required, wavelength_nm) == achieved_bps
        assert ao_model.predicted_strehl_bps(required + 1, wavelength_nm) < target_bps


def test_fitting_scaling_table() -> None:
    """Actuator scaling at several ratios, including fewer actuators."""
    cases = [
        (180, 200, 800, 101),
        (90, 500, 2000, 51),
        (240, 100, 900, 96),
        (120, 1000, 250, 214),
        (300, 50, 5000, 44),
    ]
    for reference_nm, before, after, expected_nm in cases:
        assert ao_model.fitting_error_nm(reference_nm, before, after) == expected_nm


def test_rss_table() -> None:
    """Root-sum-square totals, exact and rounded, hand-computed."""
    cases = [
        ((10, 20, 30, 40, 50), 74),
        ((60, 0, 80, 0, 0), 100),
        ((25, 25, 25, 25, 0), 50),
        ((100, 50, 25, 12, 6), 115),
    ]
    names = ("fitting", "temporal", "measurement", "aliasing", "anisoplanatism")
    for values, expected_nm in cases:
        terms = dict(zip(names, values, strict=True))
        assert ao_model.rss_total_nm(terms) == expected_nm
