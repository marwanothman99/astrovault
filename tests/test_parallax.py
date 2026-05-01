"""Parallax: factor geometry, synthetic recovery, distance arithmetic."""

from fractions import Fraction

import pytest

from astrovault import parallax as par
from astrovault.coordinates import MICROARCSEC_PER_DEGREE as UAS
from astrovault.errors import StateError, ValidationError
from astrovault.exact_fit import solve_least_squares
from astrovault.store import Store
from tests.astrometry_seed import make_measurement
from tests.conftest import raises_code


@pytest.fixture()
def parallax_store(astrometry_store: Store) -> Store:
    return astrometry_store


def test_factor_signs_at_new_year_for_equinox_target() -> None:
    # 2027.0: Sun near RA 281 deg, Dec -23 deg. For a target at
    # RA 0, Dec 0 the east factor is cos(dec_sun) sin(ra_sun),
    # strongly negative; north factor is sin(dec_sun), negative.
    east, north = par.parallax_factors(0, 0, 2_027_000_000)
    assert east < -800_000
    assert -450_000 < north < -300_000
    # Half a year later both factors flip sign.
    east_july, north_july = par.parallax_factors(0, 0, 2_027_500_000)
    assert east_july > 800_000
    assert north_july > 300_000


def test_epoch_to_datetime_linear_across_year() -> None:
    moment = par.epoch_to_datetime(2_027_500_000)
    assert moment.year == 2027 and moment.month == 7
    assert par.epoch_to_datetime(2_027_000_000).month == 1


def seed_parallax_series(store: Store, parallax_mas: int = 100) -> None:
    """Quarterly epochs 2018-2021, PM 250/-120 mas/yr, known parallax."""
    nominal_ra, nominal_dec = 150 * UAS, -30 * UAS
    for index in range(16):
        epoch_micro = 2_018_000_000 + index * 250_000
        years_from_2020 = (epoch_micro - 2_020_000_000) / 1_000_000
        factor_ra, factor_dec = par.parallax_factors(nominal_ra, nominal_dec, epoch_micro)
        east_uas = round(
            50_000 + 250_000 * years_from_2020 + parallax_mas * 1000 * factor_ra / 1_000_000
        )
        north_uas = round(
            -20_000 - 120_000 * years_from_2020 + parallax_mas * 1000 * factor_dec / 1_000_000
        )
        make_measurement(
            store,
            epoch_micro_year=epoch_micro,
            epoch=None,
            ra_offset_microarcsec=east_uas,
            dec_offset_microarcsec=north_uas,
            ra_offset=None,
            dec_offset=None,
            uncertainty="0.005",
        )


def test_synthetic_parallax_and_proper_motion_recovered(parallax_store: Store) -> None:
    seed_parallax_series(parallax_store, parallax_mas=100)
    report = par.fit_parallax(parallax_store, "pm-1")
    assert abs(int(report["parallax_milli_arcsec"]) - 100) <= 2  # type: ignore[arg-type]
    assert abs(int(report["parallax_ra_milli_arcsec"]) - 100) <= 3  # type: ignore[arg-type]
    assert abs(int(report["parallax_dec_milli_arcsec"]) - 100) <= 3  # type: ignore[arg-type]
    assert abs(int(report["pm_ra_milli_arcsec_per_year"]) - 250) <= 2  # type: ignore[arg-type]
    assert abs(int(report["pm_dec_milli_arcsec_per_year"]) + 120) <= 2  # type: ignore[arg-type]
    # 100 mas is 10 parsecs and distance modulus zero, by definition.
    assert report["distance_parsecs"] == "10"
    assert report["distance_modulus_mag"] == "0"
    assert report["ok"] is True


def test_negative_parallax_reported_without_distance(parallax_store: Store) -> None:
    seed_parallax_series(parallax_store, parallax_mas=-40)
    report = par.fit_parallax(parallax_store, "pm-1")
    assert int(report["parallax_milli_arcsec"]) < 0  # type: ignore[arg-type]
    assert report["distance_parsecs"] is None
    assert report["ok"] is False


def test_parallax_refusals(parallax_store: Store) -> None:
    with raises_code(StateError, "insufficient_measurements"):
        par.fit_parallax(parallax_store, "pm-1")
    for index in range(4):
        make_measurement(
            parallax_store,
            epoch_micro_year=2_020_000_000 + index * 10_000,
            epoch=None,
            ra_offset="0",
            dec_offset="0",
        )
    with raises_code(StateError, "insufficient_parallax_span"):
        par.fit_parallax(parallax_store, "pm-1")


def test_distance_report_exact_arithmetic() -> None:
    report = par.distance_report(parallax="0.01", apparent_magnitude="12")
    # 10 mas -> 100 pc exactly; modulus 5 log10(100) - 5 = 5;
    # absolute magnitude 12 - 5 = 7.
    assert report["distance_parsecs_exact"] == "100"
    assert report["distance_milli_parsecs"] == 100_000
    assert report["distance_modulus_milli_mag"] == 5000
    assert report["absolute_magnitude"] == "7"
    # 100 pc at 3.26156 ly/pc is 326156 milli-light-years.
    assert report["distance_milli_light_years"] == 326_156
    third = par.distance_report(parallax_milli_arcsec=3)
    assert third["distance_parsecs_exact"] == "1000/3"
    with raises_code(ValidationError, "out_of_range"):
        par.distance_report(parallax="0")
    with raises_code(ValidationError, "ambiguous_quantity"):
        par.distance_report(parallax="0.1", parallax_milli_arcsec=100)


def test_exact_least_squares_solver_and_singularity() -> None:
    # y = 1 + 2x exactly at x = 0, 1, 2, 3.
    design = [(1, x) for x in range(4)]
    assert solve_least_squares(design, [1, 3, 5, 7]) == (Fraction(1), Fraction(2))
    # Collinear columns: second column is twice the first.
    singular = [(1, 2), (2, 4), (3, 6)]
    assert solve_least_squares(singular, [1, 2, 3]) is None
