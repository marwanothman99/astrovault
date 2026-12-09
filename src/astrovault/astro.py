"""Pure astronomy: sidereal time and equatorial/horizontal transforms.

Planning-grade mathematics, not an ephemeris. Coordinates are taken as
given (no precession, nutation, aberration, or refraction is applied),
times are UTC, and angles are decimal degrees unless a name says
otherwise. Formulas follow Meeus, *Astronomical Algorithms* (2nd ed.):
Julian date (ch. 7), sidereal time (ch. 12, eq. 12.4), and the
equatorial-to-horizontal transform (ch. 13). Computed angles are floats
internally; callers round deterministically for display (see
:func:`rounded`), while stored quantities elsewhere stay exact integers.
"""

from __future__ import annotations

import math
from datetime import datetime, timezone

from astrovault.errors import refuse

# Julian date of 2000-01-01 12:00 UTC (J2000.0) and the Unix epoch.
J2000_JD = 2451545.0
UNIX_EPOCH_JD = 2440587.5
# GMST at J2000.0 in degrees, and its rate per Julian day (Meeus 12.4).
_GMST_J2000_DEG = 280.46061837
_GMST_RATE_DEG_PER_DAY = 360.98564736629
# One sidereal day in solar days: hour angle advances 360 degrees in this
# span, so transit-relative times divide by it.
SIDEREAL_DAY_SOLAR_DAYS = 0.99726956633
# Airmass is sec(zenith distance); the plane-parallel value explodes at
# the horizon, so it is capped here and refused at/below the horizon.
AIRMASS_CAP = 40.0


def normalize_degrees(angle: float) -> float:
    """Wrap an angle into [0, 360)."""
    wrapped = math.fmod(angle, 360.0)
    return wrapped + 360.0 if wrapped < 0.0 else wrapped


def normalize_signed_degrees(angle: float) -> float:
    """Wrap an angle into [-180, 180); the hour-angle convention."""
    wrapped = normalize_degrees(angle)
    return wrapped - 360.0 if wrapped >= 180.0 else wrapped


def rounded(value: float, places: int = 4) -> float:
    """Deterministic display rounding; -0.0 is reported as 0.0."""
    result = round(value, places)
    return 0.0 if result == 0.0 else result


def julian_date(moment: datetime) -> float:
    """Julian date of a UTC datetime (naive values are read as UTC)."""
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.timestamp() / 86400.0 + UNIX_EPOCH_JD


def gmst_degrees(moment: datetime) -> float:
    """Greenwich mean sidereal time in degrees, in [0, 360).

    Meeus eq. 12.4: the linear term dominates; the small quadratic and
    cubic terms in Julian centuries from J2000.0 are kept so the value
    stays accurate to well under an arcsecond over centuries.
    """
    jd = julian_date(moment)
    centuries = (jd - J2000_JD) / 36525.0
    theta = (
        _GMST_J2000_DEG
        + _GMST_RATE_DEG_PER_DAY * (jd - J2000_JD)
        + 0.000387933 * centuries**2
        - centuries**3 / 38710000.0
    )
    return normalize_degrees(theta)


def lst_degrees(moment: datetime, longitude_deg: float) -> float:
    """Local mean sidereal time in degrees for an east-positive longitude."""
    return normalize_degrees(gmst_degrees(moment) + longitude_deg)


def hour_angle_degrees(moment: datetime, longitude_deg: float, ra_deg: float) -> float:
    """Hour angle in [-180, 180): negative east of the meridian, 0 at transit."""
    return normalize_signed_degrees(lst_degrees(moment, longitude_deg) - ra_deg)


def altaz_from_hour_angle(
    *, latitude_deg: float, dec_deg: float, hour_angle_deg: float
) -> tuple[float, float]:
    """(altitude, azimuth) in degrees; azimuth from north, eastward.

    At the zenith/nadir azimuth is degenerate; atan2 still returns a
    deterministic value there, which callers should not over-interpret.
    """
    lat, dec, ha = (math.radians(v) for v in (latitude_deg, dec_deg, hour_angle_deg))
    # Horizontal unit-vector components; atan2 keeps altitude accurate
    # near the zenith, where asin(sin_alt) loses precision.
    up = math.sin(dec) * math.sin(lat) + math.cos(dec) * math.cos(lat) * math.cos(ha)
    north = math.sin(dec) * math.cos(lat) - math.cos(dec) * math.sin(lat) * math.cos(ha)
    east = -math.cos(dec) * math.sin(ha)
    altitude = math.atan2(up, math.hypot(north, east))
    azimuth = math.atan2(east, north)
    return math.degrees(altitude), normalize_degrees(math.degrees(azimuth))


def altaz(
    *, moment: datetime, latitude_deg: float, longitude_deg: float, ra_deg: float, dec_deg: float
) -> tuple[float, float]:
    """(altitude, azimuth) of a target at a site and UTC instant."""
    ha = hour_angle_degrees(moment, longitude_deg, ra_deg)
    return altaz_from_hour_angle(latitude_deg=latitude_deg, dec_deg=dec_deg, hour_angle_deg=ha)


def altitude_degrees(
    moment: datetime, latitude_deg: float, longitude_deg: float, ra_deg: float, dec_deg: float
) -> float:
    """Altitude alone, for callers that never read the azimuth."""
    altitude, _azimuth = altaz(
        moment=moment,
        latitude_deg=latitude_deg,
        longitude_deg=longitude_deg,
        ra_deg=ra_deg,
        dec_deg=dec_deg,
    )
    return altitude


def airmass(altitude_deg: float) -> float:
    """Plane-parallel airmass sec(z), capped at :data:`AIRMASS_CAP`.

    Refused at or below the horizon, where the model is meaningless;
    between roughly 0 and 1.4 degrees the cap, not sec(z), is returned
    and should be read as "very high", not as a precise value.
    """
    if altitude_deg <= 0.0:
        raise refuse(
            "below_horizon",
            f"airmass is undefined at or below the horizon: altitude {altitude_deg} deg",
        )
    return min(1.0 / math.cos(math.radians(90.0 - altitude_deg)), AIRMASS_CAP)


def parallactic_angle_degrees(
    *, latitude_deg: float, dec_deg: float, hour_angle_deg: float
) -> float:
    """Parallactic angle in (-180, 180]: field rotation at the target.

    Zero on the meridian for a target culminating south (northern site);
    the sign flips between the eastern and western halves of the sky.
    """
    lat, dec, ha = (math.radians(v) for v in (latitude_deg, dec_deg, hour_angle_deg))
    angle = math.atan2(math.sin(ha), math.tan(lat) * math.cos(dec) - math.sin(dec) * math.cos(ha))
    return math.degrees(angle)


def angular_separation_degrees(
    ra1_deg: float, dec1_deg: float, ra2_deg: float, dec2_deg: float
) -> float:
    """Great-circle separation via the numerically stable atan2 form.

    Accurate for both tiny separations (where the spherical law of
    cosines loses precision) and near-antipodal pairs.
    """
    dec1, dec2 = math.radians(dec1_deg), math.radians(dec2_deg)
    delta_ra = math.radians(ra2_deg - ra1_deg)
    numerator = math.hypot(
        math.cos(dec2) * math.sin(delta_ra),
        math.cos(dec1) * math.sin(dec2) - math.sin(dec1) * math.cos(dec2) * math.cos(delta_ra),
    )
    denominator = math.sin(dec1) * math.sin(dec2) + math.cos(dec1) * math.cos(dec2) * math.cos(
        delta_ra
    )
    return math.degrees(math.atan2(numerator, denominator))


def transit_altitude_degrees(latitude_deg: float, dec_deg: float) -> float:
    """Altitude at upper culmination: 90 - |latitude - declination|."""
    return 90.0 - abs(latitude_deg - dec_deg)


def lower_culmination_altitude_degrees(latitude_deg: float, dec_deg: float) -> float:
    """Altitude at lower culmination (hour angle 180 degrees)."""
    altitude, _azimuth = altaz_from_hour_angle(
        latitude_deg=latitude_deg, dec_deg=dec_deg, hour_angle_deg=180.0
    )
    return altitude
