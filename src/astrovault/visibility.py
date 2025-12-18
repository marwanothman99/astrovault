"""Target visibility for one site and night, and constraint evaluation.

A night is the 24-hour window centred on local apparent midnight (see
``astro_bodies.night_window``). Visibility is geometric: altitude above
a limit intersected with astronomical darkness. Whether that is good
enough for a particular proposal is the constraint profile's call,
evaluated instant by instant in :func:`evaluate_instant`.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from astrovault import astro, astro_bodies
from astrovault.errors import refuse
from astrovault.vocab_operations import TWILIGHT_LEVELS


@dataclass(frozen=True)
class ObservingConstraints:
    """One proposal's observing constraints, in display units.

    Stored profiles keep exact integer tenths/percent (see
    ``constraints.py``); this value object is what evaluation consumes.
    Defaults are the network defaults: 20 degrees minimum altitude,
    airmass at most 2.0, any Moon illumination, no Moon separation
    floor, astronomical darkness required.
    """

    min_altitude_deg: float = 20.0
    max_airmass: float = 2.0
    max_moon_illumination_percent: int = 100
    min_moon_separation_deg: float = 0.0
    twilight_level: str = "astronomical"

    def __post_init__(self) -> None:
        checks = (
            (0.0 <= self.min_altitude_deg <= 90.0, "min_altitude_deg must be in [0, 90]"),
            (1.0 <= self.max_airmass <= astro.AIRMASS_CAP, "max_airmass must be in [1, 40]"),
            (
                0 <= self.max_moon_illumination_percent <= 100,
                "max_moon_illumination_percent must be in [0, 100]",
            ),
            (
                0.0 <= self.min_moon_separation_deg <= 180.0,
                "min_moon_separation_deg must be in [0, 180]",
            ),
            (
                self.twilight_level in TWILIGHT_LEVELS,
                f"twilight_level must be one of {', '.join(TWILIGHT_LEVELS)}",
            ),
        )
        for ok, message in checks:
            if not ok:
                raise refuse("invalid_constraints", message)

    @property
    def depression_deg(self) -> float:
        return astro_bodies.TWILIGHT_DEPRESSIONS[self.twilight_level]

    def as_dict(self) -> dict[str, object]:
        return {
            "min_altitude_deg": self.min_altitude_deg,
            "max_airmass": self.max_airmass,
            "max_moon_illumination_percent": self.max_moon_illumination_percent,
            "min_moon_separation_deg": self.min_moon_separation_deg,
            "twilight_level": self.twilight_level,
        }


def transit_time(window_start: datetime, longitude_deg: float, ra_deg: float) -> datetime:
    """First upper culmination at or after ``window_start``."""
    hour_angle = astro.hour_angle_degrees(window_start, longitude_deg, ra_deg)
    delta_deg = astro.normalize_degrees(-hour_angle)
    hours = delta_deg / 360.0 * 24.0 * astro.SIDEREAL_DAY_SOLAR_DAYS
    return window_start + timedelta(hours=hours)


def above_limit_half_span_hours(
    latitude_deg: float, dec_deg: float, min_altitude_deg: float
) -> float | None:
    """Hours either side of culmination above the limit; None if circumpolar.

    The caller must already have excluded the never-above case
    (transit altitude below the limit), so the cosine argument lies
    in [-1, 1] up to float noise at the grazing edge. Shared by the
    nightly visibility report and transit-window observability, so
    both judge "above the limit" with the same geometry.
    """
    lowest = astro.lower_culmination_altitude_degrees(latitude_deg, dec_deg)
    if lowest >= min_altitude_deg:
        return None
    lat, dec, limit = (math.radians(v) for v in (latitude_deg, dec_deg, min_altitude_deg))
    cos_ha = (math.sin(limit) - math.sin(lat) * math.sin(dec)) / (math.cos(lat) * math.cos(dec))
    hour_angle_deg = math.degrees(math.acos(max(-1.0, min(1.0, cos_ha))))
    return hour_angle_deg / 360.0 * 24.0 * astro.SIDEREAL_DAY_SOLAR_DAYS


def overlap_seconds(
    intervals: list[tuple[datetime, datetime]], others: list[tuple[datetime, datetime]]
) -> float:
    """Total seconds covered by both interval sets (pairwise overlap)."""
    total = 0.0
    for start, end in intervals:
        for other_start, other_end in others:
            overlap = (min(end, other_end) - max(start, other_start)).total_seconds()
            if overlap > 0.0:
                total += overlap
    return total


def intersect_intervals(
    intervals: list[tuple[datetime, datetime]], others: list[tuple[datetime, datetime]]
) -> list[tuple[datetime, datetime]]:
    """The pairwise intersections of two interval sets, in order."""
    pieces = []
    for start, end in intervals:
        for other_start, other_end in others:
            low, high = max(start, other_start), min(end, other_end)
            if high > low:
                pieces.append((low, high))
    return sorted(pieces)


def visibility_report(
    *,
    latitude_deg: float,
    longitude_deg: float,
    ra_deg: float,
    dec_deg: float,
    on_date: date,
    min_altitude_deg: float = 20.0,
) -> dict[str, object]:
    """Transit, rise/set at the altitude limit, and dark visible minutes.

    Classification is ``circumpolar`` (always above the limit),
    ``never_above_limit``, or ``rises_and_sets``. Rise/set are the
    crossings around this night's transit and may fall just outside the
    night window; visible minutes intersect the above-limit span (and
    its sidereal-day neighbours) with astronomical darkness, so polar
    day reports zero with reason ``no_astronomical_night`` rather than
    failing.
    """
    if not 0.0 <= min_altitude_deg <= 90.0:
        raise refuse(
            "invalid_constraints", f"min_altitude_deg must be in [0, 90]: {min_altitude_deg}"
        )
    start, end = astro_bodies.night_window(on_date, longitude_deg)
    transit = transit_time(start, longitude_deg, ra_deg)
    max_altitude = astro.transit_altitude_degrees(latitude_deg, dec_deg)
    dark = astro_bodies.dark_intervals(latitude_deg, longitude_deg, start, end, 18.0)
    rise_at: str | None = None
    set_at: str | None = None
    if max_altitude < min_altitude_deg:
        classification = "never_above_limit"
        visible = 0.0
    else:
        half_span = above_limit_half_span_hours(latitude_deg, dec_deg, min_altitude_deg)
        if half_span is None:
            classification = "circumpolar"
            visible = overlap_seconds([(start, end)], dark) / 60.0
        else:
            classification = "rises_and_sets"
            span = timedelta(hours=half_span)
            rise_at = astro_bodies.format_instant(transit - span)
            set_at = astro_bodies.format_instant(transit + span)
            sidereal_day = timedelta(days=astro.SIDEREAL_DAY_SOLAR_DAYS)
            above = [
                (transit - span + shift, transit + span + shift)
                for shift in (-sidereal_day, timedelta(0), sidereal_day)
            ]
            visible = overlap_seconds(above, dark) / 60.0
    moon_ra, moon_dec = astro_bodies.moon_position(transit)
    reasons: list[str] = []
    if classification == "never_above_limit":
        reasons.append("never_above_limit")
    if not dark:
        reasons.append("no_astronomical_night")
    elif visible <= 0.0 and classification != "never_above_limit":
        reasons.append("not_up_during_darkness")
    return {
        "date": on_date.isoformat(),
        "classification": classification,
        "min_altitude_deg": min_altitude_deg,
        "transit_at": astro_bodies.format_instant(transit),
        "transit_altitude_deg": astro.rounded(max_altitude),
        "max_altitude_deg": astro.rounded(max_altitude),
        "rise_at": rise_at,
        "set_at": set_at,
        "airmass_at_transit": (
            astro.rounded(astro.airmass(max_altitude), 3) if max_altitude > 0.0 else None
        ),
        "astronomical_dark_minutes": round(sum((b - a).total_seconds() for a, b in dark) / 60.0),
        "visible_minutes": round(visible),
        "moon_illumination_percent": astro.rounded(
            astro_bodies.moon_illumination(transit) * 100.0, 1
        ),
        "moon_separation_deg": astro.rounded(
            astro.angular_separation_degrees(ra_deg, dec_deg, moon_ra, moon_dec)
        ),
        "observable": visible > 0.0,
        "reasons": reasons,
    }


def evaluate_instant(
    *,
    latitude_deg: float,
    longitude_deg: float,
    ra_deg: float,
    dec_deg: float,
    moment: datetime,
    constraints: ObservingConstraints,
) -> dict[str, object]:
    """Target geometry at one instant, with every constraint violation.

    Violations are stable codes with the measured and required values,
    so a partial answer can list exactly why a block fails. Airmass is
    null below the horizon and counts as an airmass violation there.
    """
    altitude, azimuth = astro.altaz(
        moment=moment,
        latitude_deg=latitude_deg,
        longitude_deg=longitude_deg,
        ra_deg=ra_deg,
        dec_deg=dec_deg,
    )
    airmass = astro.airmass(altitude) if altitude > 0.0 else None
    sun_altitude = astro_bodies.solar_altitude_degrees(moment, latitude_deg, longitude_deg)
    moon_ra, moon_dec = astro_bodies.moon_position(moment)
    illumination_percent = astro_bodies.moon_illumination(moment) * 100.0
    separation = astro.angular_separation_degrees(ra_deg, dec_deg, moon_ra, moon_dec)
    violations: list[dict[str, object]] = []

    def violate(code: str, measured: float | None, required: float) -> None:
        violations.append(
            {
                "code": code,
                "measured": astro.rounded(measured) if measured is not None else None,
                "required": required,
            }
        )

    if altitude < constraints.min_altitude_deg:
        violate("altitude_below_minimum", altitude, constraints.min_altitude_deg)
    if airmass is None or airmass > constraints.max_airmass:
        violate("airmass_above_maximum", airmass, constraints.max_airmass)
    if illumination_percent > constraints.max_moon_illumination_percent:
        violate(
            "moon_illumination_above_maximum",
            illumination_percent,
            float(constraints.max_moon_illumination_percent),
        )
    if separation < constraints.min_moon_separation_deg:
        violate("moon_separation_below_minimum", separation, constraints.min_moon_separation_deg)
    if sun_altitude > -constraints.depression_deg:
        violate("twilight_not_dark", sun_altitude, -constraints.depression_deg)
    return {
        "at": astro_bodies.format_instant(moment),
        "altitude_deg": astro.rounded(altitude),
        "azimuth_deg": astro.rounded(azimuth),
        "airmass": astro.rounded(airmass, 3) if airmass is not None else None,
        "sun_altitude_deg": astro.rounded(sun_altitude),
        "moon_illumination_percent": astro.rounded(illumination_percent, 1),
        "moon_separation_deg": astro.rounded(separation),
        "violations": violations,
        "ok": not violations,
    }
