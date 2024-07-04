"""Sun/Moon/twilight against known events and ordering invariants."""

from datetime import date, datetime, timezone

import pytest

from astrovault import astro_bodies as bodies
from astrovault.declarations import TWILIGHT_LEVELS

UTC = timezone.utc


def test_twilight_vocabulary_matches_depressions() -> None:
    assert tuple(bodies.TWILIGHT_DEPRESSIONS) == TWILIGHT_LEVELS
    assert bodies.TWILIGHT_DEPRESSIONS == {
        "civil": 6.0,
        "nautical": 12.0,
        "astronomical": 18.0,
    }


def test_sun_position_solstices_and_equinox() -> None:
    # Declination extremes are the obliquity, about +/-23.44 degrees.
    _ra, dec = bodies.sun_position(datetime(2027, 6, 21, 12, tzinfo=UTC))
    assert dec == pytest.approx(23.44, abs=0.1)
    _ra, dec = bodies.sun_position(datetime(2027, 12, 21, 12, tzinfo=UTC))
    assert dec == pytest.approx(-23.44, abs=0.1)
    ra, dec = bodies.sun_position(datetime(2027, 3, 20, 12, tzinfo=UTC))
    assert dec == pytest.approx(0.0, abs=0.5)
    assert min(ra, 360.0 - ra) < 2.0  # RA near 0h at the March equinox
    ra, _dec = bodies.sun_position(datetime(2027, 9, 22, 12, tzinfo=UTC))
    assert ra == pytest.approx(180.0, abs=2.0)


def test_solar_altitude_noon_and_midnight() -> None:
    # Equator at equinox noon UTC, longitude 0: Sun near overhead.
    alt = bodies.solar_altitude_degrees(datetime(2027, 3, 20, 12, tzinfo=UTC), 0.0, 0.0)
    assert alt > 85.0
    alt = bodies.solar_altitude_degrees(datetime(2027, 3, 20, 0, tzinfo=UTC), 0.0, 0.0)
    assert alt < -85.0


def test_moon_age_illumination_and_phase_known_dates() -> None:
    new_moon = datetime(2000, 1, 6, 18, 14, tzinfo=UTC)
    assert bodies.moon_age_days(new_moon) == pytest.approx(0.0, abs=1e-9)
    assert bodies.moon_illumination(new_moon) < 0.02
    assert bodies.moon_phase_name(new_moon) == "new"
    # Full moon and lunar eclipse 2000-01-21: illumination near 1.
    full = datetime(2000, 1, 21, 4, 44, tzinfo=UTC)
    assert bodies.moon_illumination(full) > 0.98
    assert bodies.moon_phase_name(full) == "full"
    assert 13.5 < bodies.moon_age_days(full) < 15.5
    # A week after new moon: first quarter, about half lit.
    quarter = datetime(2000, 1, 14, 13, 0, tzinfo=UTC)
    assert bodies.moon_illumination(quarter) == pytest.approx(0.5, abs=0.08)
    assert bodies.moon_phase_name(quarter) == "first-quarter"
    # Age wraps within the synodic month.
    assert 0.0 <= bodies.moon_age_days(datetime(2027, 5, 1, tzinfo=UTC)) < bodies.SYNODIC_MONTH_DAYS


def test_moon_position_sane_ranges() -> None:
    for day in range(1, 29):
        ra, dec = bodies.moon_position(datetime(2027, 3, day, tzinfo=UTC))
        assert 0.0 <= ra < 360.0
        assert -30.0 < dec < 30.0  # lunar declination stays near the ecliptic


def test_night_window_centres_local_midnight() -> None:
    start, end = bodies.night_window(date(2027, 3, 1), -70.7)
    # Local noon at longitude -70.7 is 12:00 + 70.7/15 h UTC.
    assert bodies.format_instant(start) == "2027-03-01T16:42:48Z"
    assert (end - start).days == 1
    start, _end = bodies.night_window(date(2027, 3, 1), 15.0)
    assert bodies.format_instant(start) == "2027-03-01T11:00:00Z"


def test_twilight_ordering_and_equator_night_length() -> None:
    report = bodies.twilight_report(0.0, 0.0, date(2027, 3, 20))
    civil = report["civil"]["dark_minutes"]  # type: ignore[index]
    nautical = report["nautical"]["dark_minutes"]  # type: ignore[index]
    astronomical = report["astronomical"]["dark_minutes"]  # type: ignore[index]
    sunset_dark = report["sun"]["dark_minutes"]  # type: ignore[index]
    assert sunset_dark > civil > nautical > astronomical
    # Equator equinox: 12h night minus 18deg/15deg-per-hour at each end
    # is about 9.6h = 576 dark minutes.
    assert astronomical == pytest.approx(576, abs=20)
    for level in TWILIGHT_LEVELS:
        summary = report[level]  # type: ignore[index]
        assert summary["status"] == "normal"
        assert summary["dusk_at"] < summary["dawn_at"]  # type: ignore[operator]
        assert summary["interval_count"] == 1


def test_twilight_symmetry_around_local_midnight() -> None:
    # At longitude 0 the dark interval is roughly symmetric about 00:00 UTC.
    summary = bodies.twilight_summary(40.0, 0.0, date(2027, 3, 20), 18.0)
    dusk = datetime.fromisoformat(str(summary["dusk_at"]).replace("Z", "+00:00"))
    dawn = datetime.fromisoformat(str(summary["dawn_at"]).replace("Z", "+00:00"))
    midpoint = dusk + (dawn - dusk) / 2
    assert abs((midpoint - datetime(2027, 3, 21, 0, tzinfo=UTC)).total_seconds()) < 1800


def test_solstice_night_longer_in_winter_hemisphere() -> None:
    june_south = bodies.twilight_summary(-30.0, 0.0, date(2027, 6, 21), 18.0)
    june_north = bodies.twilight_summary(30.0, 0.0, date(2027, 6, 21), 18.0)
    december_south = bodies.twilight_summary(-30.0, 0.0, date(2027, 12, 21), 18.0)
    december_north = bodies.twilight_summary(30.0, 0.0, date(2027, 12, 21), 18.0)
    assert june_south["dark_minutes"] > june_north["dark_minutes"]  # type: ignore[operator]
    assert december_north["dark_minutes"] > december_south["dark_minutes"]  # type: ignore[operator]
    # Same latitude magnitude, opposite solstice: near-mirror night lengths.
    assert june_south["dark_minutes"] == pytest.approx(  # type: ignore[arg-type]
        december_north["dark_minutes"],
        abs=30,  # type: ignore[arg-type]
    )


def test_polar_day_and_night() -> None:
    # North pole at June solstice: the Sun never sets.
    summary = bodies.twilight_summary(90.0, 0.0, date(2027, 6, 21), 18.0)
    assert summary["status"] == "always_light"
    assert summary["dark_minutes"] == 0
    assert summary["dusk_at"] is None and summary["dawn_at"] is None
    # December solstice at the pole: astronomical darkness all window.
    summary = bodies.twilight_summary(90.0, 0.0, date(2027, 12, 21), 18.0)
    assert summary["status"] == "always_dark"
    assert summary["dark_minutes"] == 1440
    # High latitude summer: civil darkness exists, astronomical may not.
    summary = bodies.twilight_summary(60.0, 0.0, date(2027, 6, 21), 18.0)
    assert summary["status"] in ("always_light", "normal", "partial")
    assert summary["dark_minutes"] < 240


def test_dark_intervals_partial_at_window_edge() -> None:
    # A window starting in darkness yields a partial summary, not a crash:
    # use a depression the Sun crosses only once inside a short window by
    # asking for the full night at a latitude with a midday twilight dip.
    # Latitude 75 in mid-January: civil darkness runs from before local
    # noon until the Sun climbs past -6 degrees the next morning.
    summary = bodies.twilight_summary(75.0, 0.0, date(2027, 1, 15), 6.0)
    assert summary["status"] == "partial"
    assert summary["dusk_at"] is None
    assert summary["dawn_at"] is not None
    assert 1400 < summary["dark_minutes"] < 1440  # type: ignore[operator]
