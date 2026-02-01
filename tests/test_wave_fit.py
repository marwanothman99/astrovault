"""Exact polynomial fit: known coefficients, hand RMS, inverse.

The quadratic oracle is lambda = 4000 + 1.0*x + 0.00001*x^2
angstrom (x in pixels): at x=4000 that is 8160 angstrom exactly,
and in nano-units of a milli-angstrom the coefficients are
4e15, 1e12, 1e7. The noisy-line oracle is computed by hand in
the test body.

Oracle provenance: the quadratic coefficients, the noisy-line
residuals, and the cubic recovery in this file were computed
by hand from the stated polynomials before the implementation
existed.  If a future refactor changes rounding, monotonicity,
or the normal-equation solve, these tests are meant to fail
against the hand arithmetic, not to be updated to match the
new output.  Changing an expected value here requires redoing
the hand computation and saying so in the commit message.

The monotonicity cases matter beyond the fit itself: a cubic
whose derivative touches zero inside the range is refused
even though it never reverses, because inversion at the
touching point has no unique answer.  That refusal is pinned
here so a later optimisation cannot quietly relax it.
"""

from fractions import Fraction

from astrovault.errors import StateError, ValidationError
from astrovault.wave_fit import (
    _rms_milli,
    _solve,
    derivative,
    evaluate,
    fit_polynomial,
    invert,
    monotonic_direction,
)
from tests.conftest import raises_code

QUADRATIC = (4_000_000_000_000_000, 1_000_000_000_000, 10_000_000, 0)


def quadratic_matches() -> list[tuple[int, int]]:
    matches = []
    for pixel in range(0, 4001, 500):
        wavelength = 4_000_000 + 1000 * pixel + pixel * pixel // 100
        matches.append((pixel * 1000, wavelength))
    return matches


def test_fit_recovers_known_quadratic() -> None:
    result = fit_polynomial(quadratic_matches(), 2)
    assert result["coefficients"] == QUADRATIC
    assert result["rms_milli_angstrom"] == 0
    assert result["max_residual_milli_angstrom"] == 0
    assert result["exact_fit"] is False
    assert result["pixel_min_milli"] == 0 and result["pixel_max_milli"] == 4_000_000
    assert evaluate(QUADRATIC, 4_000_000) == 8_160_000
    # d lambda/dx at x=1000: 1000 + 2*0.01*1000 = 1020 mA/pixel.
    assert derivative(QUADRATIC, 1_000_000) == 1020


def test_fit_cubic_exact_through_four_points() -> None:
    # lambda(mA) = 3_000_000 + 500x + 0.02x^2 - 0.000001x^3 at
    # x = 0, 1000, 2000, 3000 gives the wavelengths below.
    matches = [
        (0, 3_000_000),
        (1_000_000, 3_519_000),
        (2_000_000, 4_072_000),
        (3_000_000, 4_653_000),
    ]
    result = fit_polynomial(matches, 3)
    assert result["coefficients"] == (
        3_000_000_000_000_000,
        500_000_000_000,
        20_000_000,
        -1000,
    )
    assert result["exact_fit"] is True and result["rms_milli_angstrom"] == 0


def test_fit_noisy_line_hand_computed_rms() -> None:
    # Offsets 0, 2000, 3000, 6000 mA at x=0..3: slope 1900,
    # intercept -100 (relative), residuals 100, 200, -700, 400.
    # RMS = sqrt(700000/4) = sqrt(175000) = 418.33 -> 418.
    matches = [(0, 1_000_000), (1000, 1_002_000), (2000, 1_003_000), (3000, 1_006_000)]
    result = fit_polynomial(matches, 1)
    assert result["coefficients"] == (999_900_000_000_000, 1_900_000_000_000, 0, 0)
    assert result["residuals"] == [Fraction(100), Fraction(200), Fraction(-700), Fraction(400)]
    assert result["rms_milli_angstrom"] == 418
    assert result["max_residual_milli_angstrom"] == 700


def test_rms_rounding_half_even_ties() -> None:
    assert _rms_milli([Fraction(5, 2)]) == 2
    assert _rms_milli([Fraction(7, 2)]) == 4
    assert _rms_milli([Fraction(3)]) == 3


def test_fit_refusals() -> None:
    with raises_code(StateError, "insufficient_matches"):
        fit_polynomial([(0, 5_000_000), (1000, 5_001_000)], 2)
    with raises_code(StateError, "insufficient_matches"):
        fit_polynomial([(0, 5_000_000), (0, 5_001_000), (1000, 5_002_000)], 2)
    with raises_code(ValidationError, "too_many_matches"):
        fit_polynomial([(index, 5_000_000 + index) for index in range(501)], 1)
    with raises_code(ValidationError, "out_of_range"):
        fit_polynomial(quadratic_matches(), 4)
    with raises_code(StateError, "fit_not_monotonic"):
        fit_polynomial([(0, 5_000_000), (1_000_000, 6_000_000), (2_000_000, 5_000_000)], 2)
    with raises_code(StateError, "fit_out_of_bounds"):
        fit_polynomial([(0, 100_000), (1, 100_000_000)], 1)
    with raises_code(StateError, "fit_singular"):
        _solve([[Fraction(1), Fraction(1)], [Fraction(2), Fraction(2)]], [Fraction(1), Fraction(2)])


def test_monotonic_directions() -> None:
    assert monotonic_direction(QUADRATIC, 0, 4_000_000) == 1
    decreasing = (8_000_000_000_000_000, -1_000_000_000_000, 0, 0)
    assert monotonic_direction(decreasing, 0, 4_000_000) == -1
    flat = (5_000_000_000_000_000, 0, 0, 0)
    assert monotonic_direction(flat, 0, 4_000_000) == 0
    # 0.001*(x-2000)^3: derivative touches zero at the vertex.
    cubic = (-8_000_000_000_000_000, 12_000_000_000_000, -6_000_000_000, 1_000_000)
    assert monotonic_direction(cubic, 0, 4_000_000) == 0
    assert monotonic_direction(cubic, 3_000_000, 4_000_000) == 1


def test_invert_round_trip_and_refusals() -> None:
    wavelength = evaluate(QUADRATIC, 1_234_000)
    assert wavelength == Fraction(5_249_227_560, 1000)
    pixel = invert(QUADRATIC, 0, 4_000_000, 5_249_228)
    assert abs(pixel - 1_234_000) <= 2
    linear = (4_000_000_000_000_000, 1_000_000_000_000, 0, 0)
    assert invert(linear, 0, 4_000_000, 6_000_000) == 2_000_000
    decreasing = (8_000_000_000_000_000, -1_000_000_000_000, 0, 0)
    assert invert(decreasing, 0, 4_000_000, 6_000_000) == 2_000_000
    with raises_code(StateError, "wavelength_out_of_range"):
        invert(linear, 0, 4_000_000, 9_000_000)
    with raises_code(StateError, "solution_not_monotonic"):
        invert((5_000_000_000_000_000, 0, 0, 0), 0, 4_000_000, 5_000_000)
