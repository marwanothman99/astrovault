"""Astronomy core: independently computed reference values.

Expected values come from known constants (GMST at J2000.0), closed-form
geometry (zenith/meridian cases), or a second formulation written here
(spherical law of cosines for separation), never from the code under test
restated.
"""

import math
from datetime import datetime, timedelta, timezone

import pytest

from astrovault import astro
from astrovault.errors import ValidationError
from tests.conftest import raises_code

UTC = timezone.utc
J2000 = datetime(2000, 1, 1, 12, 0, tzinfo=UTC)


def test_angle_normalisation() -> None:
    assert astro.normalize_degrees(370.0) == 10.0
    assert astro.normalize_degrees(-10.0) == 350.0
    assert astro.normalize_degrees(360.0) == 0.0
    assert astro.normalize_signed_degrees(190.0) == -170.0
    assert astro.normalize_signed_degrees(-190.0) == 170.0
    assert astro.normalize_signed_degrees(180.0) == -180.0
    assert astro.rounded(-0.00001) == 0.0
    assert astro.rounded(1.23456789) == 1.2346


def test_julian_date_known_epochs() -> None:
    assert astro.julian_date(J2000) == pytest.approx(2451545.0, abs=1e-9)
    # Unix epoch is JD 2440587.5 by definition.
    assert astro.julian_date(datetime(1970, 1, 1, tzinfo=UTC)) == 2440587.5
    # Naive datetimes are read as UTC, matching the rest of Astrovault.
    assert astro.julian_date(datetime(2000, 1, 1, 12, 0)) == pytest.approx(2451545.0)
    assert astro.julian_date(J2000 + timedelta(days=1)) == pytest.approx(2451546.0)


def test_gmst_at_j2000_and_rate() -> None:
    # Published GMST at J2000.0: 18h41m50.548s = 280.46061837 degrees.
    assert astro.gmst_degrees(J2000) == pytest.approx(280.46061837, abs=1e-6)
    # One solar day later GMST advances 0.98564736629 degrees past 360.
    later = astro.gmst_degrees(J2000 + timedelta(days=1))
    assert later == pytest.approx(280.46061837 + 0.98564736629, abs=1e-5)
    # LST is GMST shifted by east longitude, wrapped.
    assert astro.lst_degrees(J2000, -70.7) == pytest.approx(280.46061837 - 70.7, abs=1e-6)
    assert astro.lst_degrees(J2000, 100.0) == pytest.approx(20.46061837, abs=1e-6)


def test_hour_angle_sign_and_transit() -> None:
    # At J2000 GMST is 280.46 deg; a target there transits at lon 0.
    assert astro.hour_angle_degrees(J2000, 0.0, 280.46061837) == pytest.approx(0.0, abs=1e-6)
    # A target 15 degrees east (larger RA) is one hour before transit.
    assert astro.hour_angle_degrees(J2000, 0.0, 295.46061837) == pytest.approx(-15.0, abs=1e-6)
    assert astro.hour_angle_degrees(J2000, 0.0, 265.46061837) == pytest.approx(15.0, abs=1e-6)


def test_altaz_closed_form_cases() -> None:
    # Dec equal to latitude on the meridian: through the zenith.
    alt, _az = astro.altaz_from_hour_angle(latitude_deg=40.0, dec_deg=40.0, hour_angle_deg=0.0)
    assert alt == pytest.approx(90.0, abs=1e-9)
    # Equatorial target culminating from latitude 40: alt 50, due south.
    alt, az = astro.altaz_from_hour_angle(latitude_deg=40.0, dec_deg=0.0, hour_angle_deg=0.0)
    assert (alt, az) == pytest.approx((50.0, 180.0), abs=1e-9)
    # Southern site, equatorial target culminates due north.
    alt, az = astro.altaz_from_hour_angle(latitude_deg=-30.0, dec_deg=0.0, hour_angle_deg=0.0)
    assert alt == pytest.approx(60.0, abs=1e-9)
    assert az == pytest.approx(0.0, abs=1e-9)
    # Equator, equatorial target rising (HA -90): on the eastern horizon.
    alt, az = astro.altaz_from_hour_angle(latitude_deg=0.0, dec_deg=0.0, hour_angle_deg=-90.0)
    assert (alt, az) == pytest.approx((0.0, 90.0), abs=1e-9)
    alt, az = astro.altaz_from_hour_angle(latitude_deg=0.0, dec_deg=0.0, hour_angle_deg=90.0)
    assert (alt, az) == pytest.approx((0.0, 270.0), abs=1e-9)


def test_altaz_polaris_like_circumpolar_range() -> None:
    # Polaris dec +89.264 from London latitude 51.5: altitude oscillates
    # between lat - (90-dec) and lat + (90-dec) = 50.764 and 52.236.
    upper, _ = astro.altaz_from_hour_angle(latitude_deg=51.5, dec_deg=89.264, hour_angle_deg=0.0)
    lower = astro.lower_culmination_altitude_degrees(51.5, 89.264)
    assert upper == pytest.approx(51.5 + (90.0 - 89.264), abs=1e-9)
    assert lower == pytest.approx(51.5 - (90.0 - 89.264), abs=1e-9)
    assert astro.transit_altitude_degrees(51.5, 89.264) == pytest.approx(upper)
    assert astro.transit_altitude_degrees(-30.2, -60.0) == pytest.approx(60.2)


def test_altaz_via_moment_matches_hour_angle_form() -> None:
    alt, az = astro.altaz(
        moment=J2000, latitude_deg=40.0, longitude_deg=0.0, ra_deg=280.46061837, dec_deg=0.0
    )
    assert (alt, az) == pytest.approx((50.0, 180.0), abs=1e-5)


def test_airmass_secant_cap_and_refusal() -> None:
    assert astro.airmass(90.0) == pytest.approx(1.0)
    assert astro.airmass(30.0) == pytest.approx(2.0)  # sec(60 deg)
    assert astro.airmass(60.0) == pytest.approx(1.0 / math.cos(math.radians(30.0)))
    assert astro.airmass(0.5) == astro.AIRMASS_CAP  # sec(89.5) > cap
    with raises_code(ValidationError, "below_horizon", 2):
        astro.airmass(0.0)
    with raises_code(ValidationError, "below_horizon", 2):
        astro.airmass(-5.0)


def test_parallactic_angle() -> None:
    base = {"latitude_deg": 40.0, "dec_deg": 10.0}
    assert astro.parallactic_angle_degrees(hour_angle_deg=0.0, **base) == pytest.approx(0.0)
    east = astro.parallactic_angle_degrees(hour_angle_deg=-45.0, **base)
    west = astro.parallactic_angle_degrees(hour_angle_deg=45.0, **base)
    assert east == pytest.approx(-west)
    assert east < 0.0 < west
    # Independent value: atan2(sin45, tan40*cos10 - sin10*cos45).
    expected = math.degrees(
        math.atan2(
            math.sin(math.radians(45.0)),
            math.tan(math.radians(40.0)) * math.cos(math.radians(10.0))
            - math.sin(math.radians(10.0)) * math.cos(math.radians(45.0)),
        )
    )
    assert west == pytest.approx(expected, abs=1e-12)


def _law_of_cosines_separation(ra1: float, dec1: float, ra2: float, dec2: float) -> float:
    cos_sep = math.sin(math.radians(dec1)) * math.sin(math.radians(dec2)) + math.cos(
        math.radians(dec1)
    ) * math.cos(math.radians(dec2)) * math.cos(math.radians(ra2 - ra1))
    return math.degrees(math.acos(max(-1.0, min(1.0, cos_sep))))


def test_angular_separation_known_pairs() -> None:
    # Same point, antipodes, and a pole-to-equator quarter circle.
    assert astro.angular_separation_degrees(10.0, 20.0, 10.0, 20.0) == pytest.approx(0.0)
    assert astro.angular_separation_degrees(0.0, 0.0, 180.0, 0.0) == pytest.approx(180.0)
    assert astro.angular_separation_degrees(0.0, 90.0, 123.0, 0.0) == pytest.approx(90.0)
    # Vega (279.2347, +38.7837) to Deneb (310.3579, +45.2803): about 23.9 deg,
    # checked against the independent law-of-cosines formulation.
    vega_deneb = astro.angular_separation_degrees(279.2347, 38.7837, 310.3579, 45.2803)
    assert vega_deneb == pytest.approx(
        _law_of_cosines_separation(279.2347, 38.7837, 310.3579, 45.2803), abs=1e-9
    )
    assert 23.5 < vega_deneb < 24.5
    # Tiny separation stays accurate where law of cosines degrades:
    # 1 arcsecond of declination is 1/3600 degree.
    tiny = astro.angular_separation_degrees(100.0, 20.0, 100.0, 20.0 + 1.0 / 3600.0)
    assert tiny == pytest.approx(1.0 / 3600.0, rel=1e-6)
