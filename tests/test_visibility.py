"""Visibility reports: closed-form geometry and edge classifications."""

import math
from datetime import date, datetime, timedelta, timezone

import pytest

from astrovault import astro
from astrovault.errors import ValidationError
from astrovault.visibility import (
    ObservingConstraints,
    evaluate_instant,
    transit_time,
    visibility_report,
)
from tests.conftest import raises_code

UTC = timezone.utc


def _ra_transiting_at(moment: datetime, longitude: float) -> float:
    return astro.lst_degrees(moment, longitude)


def test_transit_time_is_first_culmination() -> None:
    start = datetime(2027, 3, 1, 12, tzinfo=UTC)
    ra = _ra_transiting_at(start + timedelta(hours=3), 0.0)
    transit = transit_time(start, 0.0, ra)
    assert abs((transit - (start + timedelta(hours=3))).total_seconds()) < 2.0


def test_equator_equinox_visible_minutes_closed_form() -> None:
    # Target on the equator transiting at local midnight on the equinox.
    # Above 20 deg for hour angles within acos(sin20)=70 deg, i.e.
    # 140/360 of a sidereal day = 559 minutes, inside the ~576-minute
    # astronomical night, so visible minutes are the above-limit span.
    midnight = datetime(2027, 3, 21, 0, tzinfo=UTC)
    report = visibility_report(
        latitude_deg=0.0,
        longitude_deg=0.0,
        ra_deg=_ra_transiting_at(midnight, 0.0),
        dec_deg=0.0,
        on_date=date(2027, 3, 20),
    )
    assert report["classification"] == "rises_and_sets"
    assert report["transit_altitude_deg"] == pytest.approx(90.0, abs=0.01)
    assert report["airmass_at_transit"] == pytest.approx(1.0, abs=0.001)
    assert report["visible_minutes"] == pytest.approx(559, abs=15)
    assert report["observable"] is True and report["reasons"] == []
    rise = datetime.fromisoformat(str(report["rise_at"]).replace("Z", "+00:00"))
    set_ = datetime.fromisoformat(str(report["set_at"]).replace("Z", "+00:00"))
    assert abs(((set_ - rise).total_seconds() / 60.0) - 559) < 15


def test_southern_site_transit_altitude_and_airmass() -> None:
    # Cerro Alto-like site; dec -60 culminates at 90-|-30.2+60| = 60.2 deg,
    # airmass sec(29.8 deg).
    midnight = datetime(2027, 3, 2, 4, 43, tzinfo=UTC)
    report = visibility_report(
        latitude_deg=-30.2,
        longitude_deg=-70.7,
        ra_deg=_ra_transiting_at(midnight, -70.7),
        dec_deg=-60.0,
        on_date=date(2027, 3, 1),
    )
    assert report["transit_altitude_deg"] == pytest.approx(60.2, abs=0.01)
    assert report["airmass_at_transit"] == pytest.approx(
        1.0 / math.cos(math.radians(29.8)), abs=0.002
    )
    assert report["visible_minutes"] > 300  # type: ignore[operator]
    assert report["observable"] is True


def test_circumpolar_and_never_above() -> None:
    polaris = visibility_report(
        latitude_deg=51.5,
        longitude_deg=0.0,
        ra_deg=37.95,
        dec_deg=89.264,
        on_date=date(2027, 3, 20),
    )
    assert polaris["classification"] == "circumpolar"
    assert polaris["rise_at"] is None and polaris["set_at"] is None
    # Visible for the whole astronomical night.
    assert polaris["visible_minutes"] == polaris["astronomical_dark_minutes"]
    southern = visibility_report(
        latitude_deg=51.5,
        longitude_deg=0.0,
        ra_deg=100.0,
        dec_deg=-80.0,
        on_date=date(2027, 3, 20),
    )
    assert southern["classification"] == "never_above_limit"
    assert southern["max_altitude_deg"] == pytest.approx(-41.5)
    assert southern["airmass_at_transit"] is None
    assert southern["visible_minutes"] == 0
    assert southern["observable"] is False
    assert southern["reasons"] == ["never_above_limit"]


def test_polar_day_and_night_visibility() -> None:
    june = visibility_report(
        latitude_deg=90.0,
        longitude_deg=0.0,
        ra_deg=0.0,
        dec_deg=80.0,
        on_date=date(2027, 6, 21),
    )
    assert june["visible_minutes"] == 0
    assert june["observable"] is False
    assert "no_astronomical_night" in june["reasons"]  # type: ignore[operator]
    december = visibility_report(
        latitude_deg=90.0,
        longitude_deg=0.0,
        ra_deg=0.0,
        dec_deg=80.0,
        on_date=date(2027, 12, 21),
    )
    assert december["classification"] == "circumpolar"
    assert december["visible_minutes"] == 1440
    assert december["observable"] is True


def test_up_only_in_daylight_reason() -> None:
    # Equatorial target transiting at local noon on the equinox is up
    # only while the Sun is, at a 20-degree limit.
    noon = datetime(2027, 3, 20, 12, tzinfo=UTC)
    report = visibility_report(
        latitude_deg=0.0,
        longitude_deg=0.0,
        ra_deg=_ra_transiting_at(noon, 0.0),
        dec_deg=0.0,
        on_date=date(2027, 3, 20),
    )
    assert report["visible_minutes"] == 0
    assert report["reasons"] == ["not_up_during_darkness"]


def test_invalid_min_altitude_refused() -> None:
    with raises_code(ValidationError, "invalid_constraints", 2):
        visibility_report(
            latitude_deg=0.0,
            longitude_deg=0.0,
            ra_deg=0.0,
            dec_deg=0.0,
            on_date=date(2027, 3, 20),
            min_altitude_deg=91.0,
        )


def test_constraint_profile_validation() -> None:
    assert ObservingConstraints().depression_deg == 18.0
    assert ObservingConstraints(twilight_level="civil").depression_deg == 6.0
    assert ObservingConstraints().as_dict()["max_airmass"] == 2.0
    for kwargs in (
        {"min_altitude_deg": -1.0},
        {"max_airmass": 0.5},
        {"max_moon_illumination_percent": 101},
        {"min_moon_separation_deg": 181.0},
        {"twilight_level": "dusk"},
    ):
        with raises_code(ValidationError, "invalid_constraints", 2):
            ObservingConstraints(**kwargs)  # type: ignore[arg-type]


def test_evaluate_instant_ok_and_violations() -> None:
    midnight = datetime(2027, 3, 21, 0, tzinfo=UTC)
    ra = _ra_transiting_at(midnight, 0.0)
    ok = evaluate_instant(
        latitude_deg=0.0,
        longitude_deg=0.0,
        ra_deg=ra,
        dec_deg=0.0,
        moment=midnight,
        constraints=ObservingConstraints(),
    )
    assert ok["ok"] is True and ok["violations"] == []
    assert ok["altitude_deg"] == pytest.approx(90.0, abs=0.01)
    # Same target at noon: below the limit, no airmass, Sun up.
    noon = datetime(2027, 3, 20, 12, tzinfo=UTC)
    bad = evaluate_instant(
        latitude_deg=0.0,
        longitude_deg=0.0,
        ra_deg=ra,
        dec_deg=0.0,
        moment=noon,
        constraints=ObservingConstraints(
            max_moon_illumination_percent=0, min_moon_separation_deg=179.0
        ),
    )
    codes = [v["code"] for v in bad["violations"]]  # type: ignore[union-attr]
    assert bad["ok"] is False
    assert "altitude_below_minimum" in codes
    assert "airmass_above_maximum" in codes
    assert "twilight_not_dark" in codes
    assert "moon_illumination_above_maximum" in codes
    assert "moon_separation_below_minimum" in codes
    assert bad["airmass"] is None


def test_visibility_fuzz_grid_no_exceptions_sane_ranges() -> None:
    for latitude in range(-90, 91, 15):
        for dec in range(-90, 91, 15):
            for on_date in (date(2027, 3, 20), date(2027, 6, 21), date(2027, 12, 21)):
                report = visibility_report(
                    latitude_deg=float(latitude),
                    longitude_deg=-70.7,
                    ra_deg=123.4,
                    dec_deg=float(dec),
                    on_date=on_date,
                )
                assert -90.0 <= report["max_altitude_deg"] <= 90.0  # type: ignore[operator]
                assert 0 <= report["visible_minutes"] <= 1440  # type: ignore[operator]
                assert 0 <= report["astronomical_dark_minutes"] <= 1440  # type: ignore[operator]
                assert report["visible_minutes"] <= report["astronomical_dark_minutes"]  # type: ignore[operator]
                assert report["classification"] in (
                    "circumpolar",
                    "never_above_limit",
                    "rises_and_sets",
                )
                assert 0.0 <= report["moon_illumination_percent"] <= 100.0  # type: ignore[operator]
                assert 0.0 <= report["moon_separation_deg"] <= 180.0  # type: ignore[operator]
