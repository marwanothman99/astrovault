"""Sun and Moon approximations, twilight, and the observing night.

Low-precision algorithms, honestly labelled: the solar position is the
NOAA/Meeus truncated series (about 0.01 degrees for 1950-2050), the
lunar position keeps the largest periodic terms of Meeus ch. 47 (about
0.1-0.3 degrees), and moon age/illumination derive from a mean synodic
month and the Sun-Moon elongation. That is ample for deciding whether a
target is up in darkness and clear of the Moon; it is not ephemeris
grade and must not be used for occultations or pointing.
"""

from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta, timezone

from astrovault import astro
from astrovault.declarations import TWILIGHT_LEVELS

# Solar depression (degrees below the horizon) defining each twilight.
TWILIGHT_DEPRESSIONS: dict[str, float] = {
    "civil": 6.0,
    "nautical": 12.0,
    "astronomical": 18.0,
}
# Mean synodic month and a known new moon (2000-01-06 18:14 UTC).
SYNODIC_MONTH_DAYS = 29.530588853
_NEW_MOON_EPOCH = datetime(2000, 1, 6, 18, 14, tzinfo=timezone.utc)
_PHASE_NAMES = (
    "new",
    "waxing-crescent",
    "first-quarter",
    "waxing-gibbous",
    "full",
    "waning-gibbous",
    "last-quarter",
    "waning-crescent",
)


def format_instant(moment: datetime) -> str:
    """UTC instant to whole seconds, e.g. ``2027-03-01T20:00:00Z``."""
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _ecliptic_to_equatorial(
    longitude_deg: float, latitude_deg: float, moment: datetime
) -> tuple[float, float]:
    centuries = (astro.julian_date(moment) - astro.J2000_JD) / 36525.0
    obliquity = math.radians(23.4392911 - 0.0130042 * centuries)
    lon, lat = math.radians(longitude_deg), math.radians(latitude_deg)
    ra = math.atan2(
        math.sin(lon) * math.cos(obliquity) - math.tan(lat) * math.sin(obliquity),
        math.cos(lon),
    )
    dec = math.asin(
        math.sin(lat) * math.cos(obliquity) + math.cos(lat) * math.sin(obliquity) * math.sin(lon)
    )
    return astro.normalize_degrees(math.degrees(ra)), math.degrees(dec)


def sun_position(moment: datetime) -> tuple[float, float]:
    """(RA, Dec) of the Sun in degrees; accuracy about 0.01 degrees."""
    days = astro.julian_date(moment) - astro.J2000_JD
    mean_longitude = 280.46 + 0.9856474 * days
    anomaly = math.radians(357.528 + 0.9856003 * days)
    ecliptic_longitude = mean_longitude + 1.915 * math.sin(anomaly) + 0.02 * math.sin(2.0 * anomaly)
    return _ecliptic_to_equatorial(ecliptic_longitude, 0.0, moment)


def solar_altitude_degrees(moment: datetime, latitude_deg: float, longitude_deg: float) -> float:
    """Altitude of the Sun's centre; negative below the horizon."""
    ra, dec = sun_position(moment)
    altitude, _azimuth = astro.altaz(
        moment=moment,
        latitude_deg=latitude_deg,
        longitude_deg=longitude_deg,
        ra_deg=ra,
        dec_deg=dec,
    )
    return altitude


def moon_position(moment: datetime) -> tuple[float, float]:
    """(RA, Dec) of the Moon in degrees; accuracy about 0.1-0.3 degrees."""
    centuries = (astro.julian_date(moment) - astro.J2000_JD) / 36525.0
    mean_longitude = 218.3164477 + 481267.88123421 * centuries
    elongation = math.radians(297.8501921 + 445267.1114034 * centuries)
    sun_anomaly = math.radians(357.5291092 + 35900.0502909 * centuries)
    moon_anomaly = math.radians(134.9633964 + 477198.8675055 * centuries)
    argument_latitude = math.radians(93.2720950 + 483202.0175233 * centuries)
    longitude = (
        mean_longitude
        + 6.289 * math.sin(moon_anomaly)
        + 1.274 * math.sin(2.0 * elongation - moon_anomaly)
        + 0.658 * math.sin(2.0 * elongation)
        + 0.214 * math.sin(2.0 * moon_anomaly)
        - 0.186 * math.sin(sun_anomaly)
        - 0.114 * math.sin(2.0 * argument_latitude)
    )
    latitude = (
        5.128 * math.sin(argument_latitude)
        + 0.281 * math.sin(moon_anomaly + argument_latitude)
        + 0.278 * math.sin(moon_anomaly - argument_latitude)
        + 0.173 * math.sin(2.0 * elongation - argument_latitude)
    )
    return _ecliptic_to_equatorial(longitude, latitude, moment)


def moon_age_days(moment: datetime) -> float:
    """Days since the last new moon, in [0, synodic month)."""
    elapsed = (moment.astimezone(timezone.utc) - _NEW_MOON_EPOCH).total_seconds() / 86400.0
    return elapsed % SYNODIC_MONTH_DAYS


def moon_illumination(moment: datetime) -> float:
    """Illuminated fraction in [0, 1] from the Sun-Moon elongation."""
    sun_ra, sun_dec = sun_position(moment)
    moon_ra, moon_dec = moon_position(moment)
    elongation = astro.angular_separation_degrees(sun_ra, sun_dec, moon_ra, moon_dec)
    return (1.0 - math.cos(math.radians(elongation))) / 2.0


def moon_phase_name(moment: datetime) -> str:
    """One of eight phase names from the age within the synodic month."""
    sector = int(moon_age_days(moment) / SYNODIC_MONTH_DAYS * 8.0 + 0.5) % 8
    return _PHASE_NAMES[sector]


def night_window(on_date: date, longitude_deg: float) -> tuple[datetime, datetime]:
    """The 24 hours centred on local apparent midnight of ``on_date``.

    The window starts at local apparent noon (12:00 UTC shifted by
    longitude at 15 degrees per hour), so one window always contains
    exactly one local night whatever the site's longitude, including
    nights that fall on two UTC dates.
    """
    noon_utc = datetime.combine(on_date, time(12, 0), tzinfo=timezone.utc)
    start = noon_utc - timedelta(hours=longitude_deg / 15.0)
    return start, start + timedelta(days=1)


def _crossing(
    latitude_deg: float,
    longitude_deg: float,
    depression_deg: float,
    low: datetime,
    high: datetime,
) -> datetime:
    """Bisect solar altitude + depression to a second inside [low, high]."""
    low_dark = solar_altitude_degrees(low, latitude_deg, longitude_deg) < -depression_deg
    for _ in range(40):
        middle = low + (high - low) / 2
        middle_dark = solar_altitude_degrees(middle, latitude_deg, longitude_deg) < -depression_deg
        if middle_dark == low_dark:
            low = middle
        else:
            high = middle
    return low + (high - low) / 2


def dark_intervals(
    latitude_deg: float,
    longitude_deg: float,
    start: datetime,
    end: datetime,
    depression_deg: float,
) -> list[tuple[datetime, datetime]]:
    """Intervals inside [start, end] with the Sun below ``-depression``.

    Found by scanning at five-minute steps and bisecting each sign
    change, so polar day (no interval), polar night (the whole window),
    and a brief midday twilight dip (two intervals) are all reported
    as they are rather than forced into a dusk/dawn pair.
    """
    step = timedelta(minutes=5)
    points = [start]
    while points[-1] < end:
        points.append(min(points[-1] + step, end))
    dark = [
        solar_altitude_degrees(point, latitude_deg, longitude_deg) < -depression_deg
        for point in points
    ]
    intervals: list[tuple[datetime, datetime]] = []
    opened: datetime | None = start if dark[0] else None
    for index in range(1, len(points)):
        if dark[index] == dark[index - 1]:
            continue
        crossing = _crossing(
            latitude_deg, longitude_deg, depression_deg, points[index - 1], points[index]
        )
        if dark[index]:
            opened = crossing
        elif opened is not None:
            intervals.append((opened, crossing))
            opened = None
    if opened is not None:
        intervals.append((opened, end))
    return intervals


def twilight_summary(
    latitude_deg: float, longitude_deg: float, on_date: date, depression_deg: float
) -> dict[str, object]:
    """Dusk, dawn, and dark minutes for one depression on one night."""
    start, end = night_window(on_date, longitude_deg)
    intervals = dark_intervals(latitude_deg, longitude_deg, start, end, depression_deg)
    minutes = round(sum((b - a).total_seconds() for a, b in intervals) / 60.0)
    if not intervals:
        status = "always_light"
    elif intervals == [(start, end)]:
        status = "always_dark"
    elif len(intervals) == 1 and intervals[0][0] > start and intervals[0][1] < end:
        status = "normal"
    else:
        status = "partial"
    longest = max(intervals, key=lambda pair: pair[1] - pair[0], default=None)
    return {
        "depression_deg": depression_deg,
        "status": status,
        "dusk_at": format_instant(longest[0]) if longest and longest[0] > start else None,
        "dawn_at": format_instant(longest[1]) if longest and longest[1] < end else None,
        "dark_minutes": minutes,
        "interval_count": len(intervals),
    }


def twilight_report(latitude_deg: float, longitude_deg: float, on_date: date) -> dict[str, object]:
    """Sunset/sunrise plus civil, nautical, and astronomical twilight."""
    start, end = night_window(on_date, longitude_deg)
    report: dict[str, object] = {
        "date": on_date.isoformat(),
        "window_starts_at": format_instant(start),
        "window_ends_at": format_instant(end),
        "sun": twilight_summary(latitude_deg, longitude_deg, on_date, 0.0),
    }
    for level in TWILIGHT_LEVELS:
        report[level] = twilight_summary(
            latitude_deg, longitude_deg, on_date, TWILIGHT_DEPRESSIONS[level]
        )
    return report
