"""Proper motion: synthetic recovery, significance, outliers, prediction."""

import pytest

from astrovault import proper_motion as pm
from astrovault.errors import StateError
from astrovault.store import Store
from tests.astrometry_seed import make_measurement
from tests.conftest import raises_code


@pytest.fixture()
def astro(astrometry_store: Store) -> Store:
    return astrometry_store


def seed_series(store: Store, *, outlier: bool = False) -> None:
    """East 100 + 250 mas/yr, north -50 - 120 mas/yr about 2015."""
    for year in (2010, 2012, 2014, 2016, 2018, 2020):
        east_mas = 100 + 250 * (year - 2015)
        north_mas = -50 - 120 * (year - 2015)
        if outlier and year == 2020:
            east_mas += 1000  # one arcsecond off, uncertainty 10 mas
        make_measurement(
            store,
            epoch=str(year),
            ra_offset_microarcsec=east_mas * 1000,
            dec_offset_microarcsec=north_mas * 1000,
            ra_offset=None,
            dec_offset=None,
        )


def test_synthetic_proper_motion_recovered_exactly(astro: Store) -> None:
    seed_series(astro)
    report = pm.fit_proper_motion(astro, "pm-1")
    assert report["pm_ra_milli_arcsec_per_year"] == 250
    assert report["pm_dec_milli_arcsec_per_year"] == -120
    assert report["pm_ra_exact_arcsec_per_year"] == "1/4"
    assert report["reference_epoch"] == "2015"
    assert report["intercept_ra_microarcsec"] == 100_000
    assert report["intercept_dec_microarcsec"] == -50_000
    # Total motion sqrt(250^2 + 120^2) = 277.3 mas/yr by hand.
    assert report["pm_total_milli_arcsec_per_year"] == 277
    assert report["ok"] is True and report["outliers"] == 0
    assert report["exact_two_point_fit"] is False
    # Perfect synthetic fit: significance is null, not infinity.
    assert report["significance_ra_milli_sigma"] is None
    assert report["significant_ra"] is None


def test_reference_epoch_moves_intercept_not_slope(astro: Store) -> None:
    seed_series(astro)
    report = pm.fit_proper_motion(astro, "pm-1", reference_epoch="2010")
    assert report["pm_ra_milli_arcsec_per_year"] == 250
    assert report["intercept_ra_microarcsec"] == 100_000 - 250_000 * 5


def test_outlier_flagged_and_fit_stands(astro: Store) -> None:
    seed_series(astro, outlier=True)
    report = pm.fit_proper_motion(astro, "pm-1")
    assert report["ok"] is False
    assert report["outliers"] >= 1
    residuals = report["residuals"]
    assert isinstance(residuals, list)
    flagged = [entry for entry in residuals if entry["outlier"]]
    assert flagged and flagged[-1]["epoch"] == "2020"
    # Nothing rejected: the slope is pulled, visibly, from 250.
    assert report["pm_ra_milli_arcsec_per_year"] != 250
    assert report["significance_ra_milli_sigma"] is not None


def test_noisy_series_significance(astro: Store) -> None:
    # Slope 100 mas/yr with alternating +/-20 mas noise, 11 points.
    for index, year in enumerate(range(2010, 2021)):
        noise = 20 if index % 2 else -20
        make_measurement(
            astro,
            epoch=str(year),
            ra_offset_microarcsec=(100 * (year - 2015) + noise) * 1000,
            dec_offset_microarcsec=noise * 1000,
            ra_offset=None,
            dec_offset=None,
            uncertainty="0.05",
        )
    report = pm.fit_proper_motion(astro, "pm-1")
    assert abs(int(report["pm_ra_milli_arcsec_per_year"]) - 100) <= 5  # type: ignore[arg-type]
    assert report["significant_ra"] is True
    assert report["significant_dec"] is False


def test_two_point_fit_is_exact_and_says_so(astro: Store) -> None:
    make_measurement(astro, epoch="2010", ra_offset="0", dec_offset="0")
    make_measurement(astro, epoch="2020", ra_offset="2.5", dec_offset="-1")
    report = pm.fit_proper_motion(astro, "pm-1")
    assert report["exact_two_point_fit"] is True
    assert report["pm_ra_milli_arcsec_per_year"] == 250
    assert report["pm_dec_milli_arcsec_per_year"] == -100
    assert report["significance_dec_milli_sigma"] is None


def test_insufficient_and_degenerate_series_refused(astro: Store) -> None:
    with raises_code(StateError, "insufficient_measurements"):
        pm.fit_proper_motion(astro, "pm-1")
    make_measurement(astro, epoch="2020")
    with raises_code(StateError, "insufficient_measurements"):
        pm.predict_position(astro, "pm-1", epoch="2030")
    make_measurement(astro, epoch="2020", method="manual", instrument_code=None)
    with raises_code(StateError, "degenerate_epochs"):
        pm.fit_proper_motion(astro, "pm-1")


def test_predict_position_and_extrapolation_flag(astro: Store) -> None:
    seed_series(astro)
    inside = pm.predict_position(astro, "pm-1", epoch="2015")
    assert inside["extrapolated"] is False
    assert inside["east_offset_microarcsec"] == 100_000
    future = pm.predict_position(astro, "pm-1", epoch="2030")
    assert future["extrapolated"] is True
    # East 100 + 250*15 = 3850 mas; north -50 - 120*15 = -1850 mas.
    assert future["east_offset_arcsec"] == "3.85"
    assert future["north_offset_arcsec"] == "-1.85"
    assert future["dec_microarcsec"] == -30 * 3_600_000_000 - 1_850_000
    assert future["pm_ra_milli_arcsec_per_year"] == 250
