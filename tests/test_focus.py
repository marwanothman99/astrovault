"""Focus records and the exact-rational focus-temperature regression."""

from fractions import Fraction

from astrovault import focus
from astrovault.errors import NotFoundError, ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, call_with, raises_code


def record(store: Store, temperature: str, position: int, **overrides: object) -> dict:
    defaults = {
        "telescope_code": "tel-1",
        "recorded_at": "2027-03-01T20:00:00Z",
        "temperature_c": temperature,
        "focus_position": position,
        "fwhm_arcsec": "1.25",
        "instrument_code": "cam-1",
        "filter_name": "V",
    }
    return call_with(store, focus.record_focus, defaults, overrides)


def test_record_and_list(assets: Store) -> None:
    row = record(assets, "8.5", 12_340)
    assert row["temperature_tenths"] == 85 and row["temperature_c"] == "8.5"
    assert row["fwhm_milli_arcsec"] == 1250 and row["fwhm_arcsec"] == "1.25"
    record(assets, "9.5", 12_440, recorded_at="2027-03-01T21:00:00Z", filter_name="R")
    rows, total = focus.list_focus_records(assets, telescope_code="tel-1")
    assert total == 2 and rows[0]["focus_position"] == 12_440
    rows, total = focus.list_focus_records(assets, filter_name="V")
    assert total == 1
    with raises_code(NotFoundError, "telescope_not_found"):
        record(assets, "8.5", 1, telescope_code="ghost-1")
    with raises_code(NotFoundError, "instrument_not_found"):
        record(assets, "8.5", 1, instrument_code="ghost-1")
    with raises_code(ValidationError, "invalid_choice"):
        record(assets, "8.5", 1, filter_name="Q")
    with raises_code(ValidationError, "fractional_tenths"):
        record(assets, "8.55", 1)
    with raises_code(NotFoundError, "telescope_not_found"):
        focus.list_focus_records(assets, telescope_code="ghost-1")


def test_regression_exact_known_line() -> None:
    # focus = 1000 + 1 step per tenth-degree (10 steps per degree).
    regression = focus.linear_regression([(0, 1000), (100, 1100), (200, 1200), (300, 1300)])
    assert regression["slope"] == Fraction(1)
    assert regression["intercept"] == Fraction(1000)
    assert regression["r_squared"] == Fraction(1)
    assert regression["sigma_steps"] == 0.0
    prediction = focus.predict_focus(regression, 85)
    assert prediction["predicted_focus_position"] == 1085
    assert prediction["temperature_c"] == "8.5"


def test_regression_noisy_set_hand_computed() -> None:
    # Points (0,0),(10,10),(20,20),(30,40): slope 13/10, intercept -2,
    # residuals 2,-1,-4,3; SSres 30, SStot 875, R^2 169/175.
    regression = focus.linear_regression([(0, 0), (10, 10), (20, 20), (30, 40)])
    assert regression["slope"] == Fraction(13, 10)
    assert regression["intercept"] == Fraction(-2)
    assert regression["r_squared"] == Fraction(169, 175)
    assert regression["residuals"] == [Fraction(2), Fraction(-1), Fraction(-4), Fraction(3)]
    assert focus.predict_focus(regression, 40)["predicted_focus_position"] == 50


def test_regression_insufficient_data() -> None:
    with raises_code(ValidationError, "insufficient_data"):
        focus.linear_regression([(100, 1000)])
    with raises_code(ValidationError, "insufficient_data"):
        focus.linear_regression([(100, 1000), (100, 1100)])  # one temperature
    with raises_code(ValidationError, "insufficient_data"):
        focus.linear_regression([])


def test_regression_report_with_outliers_and_prediction(assets: Store) -> None:
    # Same noisy shape scaled: temps 0,1,2,3 C; focus 0,10,20,40.
    for index, (temp, position) in enumerate([("0", 0), ("1", 10), ("2", 20), ("3", 40)]):
        record(
            assets,
            temp,
            position,
            recorded_at=f"2027-03-01T2{index}:00:00Z",
            fwhm_arcsec="1",
        )
    report = focus.regression_report(
        assets, telescope_code="tel-1", predict_temperature_c="4", sigma_k="1"
    )
    # slope 1.3 steps/tenth = 13 steps/degree; intercept -2 steps.
    assert report["record_count"] == 4
    assert report["slope_steps_per_degree_exact"] == "13/1"
    assert report["slope_milli_steps_per_degree"] == 13_000
    assert report["intercept_exact"] == "-2/1"
    assert report["r_squared_exact"] == "169/175"
    assert report["r_squared_bps"] == 9657
    # sigma = sqrt(15) = 3.873 steps; k=1 flags only residual -4.
    assert report["sigma_milli_steps"] == 3873
    assert report["outlier_count"] == 1
    outlier = report["outliers"][0]  # type: ignore[index]
    assert outlier["focus_position"] == 20 and outlier["residual_steps"] == "-4/1"
    assert report["prediction"]["predicted_focus_position"] == 50  # type: ignore[index]
    assert report["mean_fwhm_milli_arcsec"] == 1000
    # Default k=3 flags nothing here.
    assert focus.regression_report(assets, telescope_code="tel-1")["outlier_count"] == 0
    # Filter/instrument/window scoping.
    scoped = focus.regression_report(
        assets, telescope_code="tel-1", instrument_code="cam-1", filter_name="V"
    )
    assert scoped["record_count"] == 4
    with raises_code(ValidationError, "insufficient_data"):
        focus.regression_report(assets, telescope_code="tel-1", filter_name="R")
    with raises_code(NotFoundError, "telescope_not_found"):
        focus.regression_report(assets, telescope_code="ghost-1")
    with raises_code(ValidationError, "out_of_range"):
        focus.regression_report(assets, telescope_code="tel-1", sigma_k="0")
    assert ACTOR  # actor fixture convention used by record()
