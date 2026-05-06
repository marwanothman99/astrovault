"""Pure minor-planet orbit mathematics: Kepler, position, magnitude.

Planning-grade, honestly labelled. Elements are Keplerian
osculating elements taken as given -- no planetary
perturbations, no light-time correction, no aberration --
propagated with the Gaussian gravitational constant. The
Earth is a circular 1 AU orbit opposite the approximate Sun
(``astro_bodies.sun_position``, about 0.01 degrees), the same
Earth the parallax fit uses, so geocentric positions are
arcminute-class for main-belt objects and worse for
near-Earth ones. That is ample for deciding what to observe
tonight and roughly where; it is not an ephemeris for
occultation prediction, which arrives from external
computation and is recorded, not derived, here.

Decimal epochs convert at 365.25 days per year from J2000.0,
the convention the stored micro-year epoch states. Predicted
magnitude is ``H + 5*log10(r * delta)`` with r heliocentric
and delta geocentric distance in AU: no phase function, no
opposition surge, stated in every payload that reports it.
Motion is a centred one-hour finite difference of the same
geocentric position, so it inherits every approximation
above and says so.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import ROUND_HALF_EVEN, Decimal

from astrovault import astro, astro_bodies
from astrovault.coordinates import MICROARCSEC_PER_DEGREE
from astrovault.errors import refuse, state
from astrovault.reference_frames import (
    ecliptic_to_equatorial_degrees,
    equatorial_to_ecliptic,
)

# Gaussian gravitational constant, AU^1.5/day.
GAUSSIAN_CONSTANT = 0.01720209895
# Newton iteration bound and residual tolerance (radians).
KEPLER_MAX_ITERATIONS = 50
KEPLER_TOLERANCE = 1e-12
# The solver's declared eccentricity bound; storage caps e below it.
MAX_ECCENTRICITY = 0.9


@dataclass(frozen=True)
class OrbitalElements:
    """Stored exact-integer elements for one minor planet."""

    a_milli_au: int
    e_micro: int
    i_milli_deg: int
    node_milli_deg: int
    peri_milli_deg: int
    mean_anomaly_milli_deg: int
    epoch_micro_year: int
    h_milli: int

    @property
    def a_au(self) -> float:
        return self.a_milli_au / 1000.0

    @property
    def eccentricity(self) -> float:
        return self.e_micro / 1_000_000.0


@dataclass(frozen=True)
class HeliocentricPosition:
    """Ecliptic J2000 heliocentric position and anomaly state."""

    x_au: float
    y_au: float
    z_au: float
    distance_au: float
    mean_anomaly_deg: float
    eccentric_anomaly_deg: float
    true_anomaly_deg: float


@dataclass(frozen=True)
class GeocentricPosition:
    """Apparent geocentric place and derived observing figures."""

    ra_deg: float
    dec_deg: float
    distance_au: float
    heliocentric_distance_au: float
    elongation_deg: float
    phase_angle_deg: float
    magnitude_milli: int
    motion_milli_arcsec_per_hour: int
    ra_rate_milli_arcsec_per_hour: int
    dec_rate_milli_arcsec_per_hour: int


def _round_half_even(value: float) -> int:
    return int(Decimal(str(value)).quantize(Decimal(1), rounding=ROUND_HALF_EVEN))


def solve_kepler(mean_anomaly_rad: float, eccentricity: float) -> float:
    """Eccentric anomaly from mean anomaly, Newton iteration.

    Refuses eccentricity at or beyond 0.9 (and below zero):
    Newton convergence there is not the bound this solver
    declares, and an unconverged anomaly returned silently
    would poison every position derived from it.
    """
    if not math.isfinite(mean_anomaly_rad) or not math.isfinite(eccentricity):
        raise refuse("invalid_orbit", "mean anomaly and eccentricity must be finite")
    if eccentricity < 0.0 or eccentricity >= MAX_ECCENTRICITY:
        raise refuse(
            "eccentricity_out_of_range",
            f"eccentricity must be in [0, 0.9): {eccentricity}",
        )
    mean = math.atan2(math.sin(mean_anomaly_rad), math.cos(mean_anomaly_rad))
    eccentric = mean + eccentricity * math.sin(mean)
    for _ in range(KEPLER_MAX_ITERATIONS):
        residual = eccentric - eccentricity * math.sin(eccentric) - mean
        if abs(residual) <= KEPLER_TOLERANCE:
            return eccentric
        eccentric -= residual / (1.0 - eccentricity * math.cos(eccentric))
    raise state(
        "kepler_not_converged",
        f"Kepler solver did not converge for e={eccentricity}, M={mean_anomaly_rad}",
    )


def epoch_julian_date(epoch_micro_year: int) -> float:
    """Julian date of a decimal epoch year, 365.25 days per year."""
    years = epoch_micro_year / 1_000_000.0 - 2000.0
    return astro.J2000_JD + years * 365.25


def mean_motion_rad_per_day(a_au: float) -> float:
    """Mean motion from Kepler's third law, Gaussian constant."""
    return float(GAUSSIAN_CONSTANT / a_au**1.5)


def heliocentric_position(elements: OrbitalElements, moment: datetime) -> HeliocentricPosition:
    """Heliocentric ecliptic J2000 position at one instant."""
    days = astro.julian_date(moment) - epoch_julian_date(elements.epoch_micro_year)
    mean_anomaly = math.radians(elements.mean_anomaly_milli_deg / 1000.0)
    mean_anomaly += mean_motion_rad_per_day(elements.a_au) * days
    eccentricity = elements.eccentricity
    eccentric_anomaly = solve_kepler(mean_anomaly, eccentricity)
    true_anomaly = 2.0 * math.atan2(
        math.sqrt(1.0 + eccentricity) * math.sin(eccentric_anomaly / 2.0),
        math.sqrt(1.0 - eccentricity) * math.cos(eccentric_anomaly / 2.0),
    )
    distance = elements.a_au * (1.0 - eccentricity * math.cos(eccentric_anomaly))
    # Orbital-plane coordinates, rotated by perihelion argument,
    # inclination, and node into ecliptic J2000 axes.
    xp = distance * math.cos(true_anomaly)
    yp = distance * math.sin(true_anomaly)
    peri = math.radians(elements.peri_milli_deg / 1000.0)
    node = math.radians(elements.node_milli_deg / 1000.0)
    incl = math.radians(elements.i_milli_deg / 1000.0)
    cos_peri, sin_peri = math.cos(peri), math.sin(peri)
    cos_node, sin_node = math.cos(node), math.sin(node)
    cos_incl, sin_incl = math.cos(incl), math.sin(incl)
    x = (cos_peri * cos_node - sin_peri * sin_node * cos_incl) * xp + (
        -sin_peri * cos_node - cos_peri * sin_node * cos_incl
    ) * yp
    y = (cos_peri * sin_node + sin_peri * cos_node * cos_incl) * xp + (
        -sin_peri * sin_node + cos_peri * cos_node * cos_incl
    ) * yp
    z = (sin_peri * sin_incl) * xp + (cos_peri * sin_incl) * yp
    return HeliocentricPosition(
        x_au=x,
        y_au=y,
        z_au=z,
        distance_au=distance,
        mean_anomaly_deg=astro.normalize_degrees(math.degrees(mean_anomaly)),
        eccentric_anomaly_deg=astro.normalize_degrees(math.degrees(eccentric_anomaly)),
        true_anomaly_deg=astro.normalize_degrees(math.degrees(true_anomaly)),
    )


def earth_heliocentric_ecliptic(moment: datetime) -> tuple[float, float, float]:
    """Earth's heliocentric ecliptic position, circular 1 AU orbit.

    Opposite the approximate Sun: the Sun's geocentric ecliptic
    longitude from ``astro_bodies.sun_position`` plus 180
    degrees, latitude negated, distance exactly 1 AU.
    """
    sun_ra, sun_dec = astro_bodies.sun_position(moment)
    epoch_micro_year = 2_000_000_000 + round(
        (astro.julian_date(moment) - astro.J2000_JD) / 365.25 * 1_000_000
    )
    sun_lon_uas, sun_lat_uas = equatorial_to_ecliptic(
        _round_half_even(sun_ra * MICROARCSEC_PER_DEGREE),
        _round_half_even(sun_dec * MICROARCSEC_PER_DEGREE),
        epoch_micro_year,
    )
    longitude = math.radians(sun_lon_uas / MICROARCSEC_PER_DEGREE + 180.0)
    latitude = math.radians(-sun_lat_uas / MICROARCSEC_PER_DEGREE)
    return (
        math.cos(latitude) * math.cos(longitude),
        math.cos(latitude) * math.sin(longitude),
        math.sin(latitude),
    )


def predicted_magnitude_milli(h_milli: int, r_au: float, delta_au: float) -> int:
    """``H + 5*log10(r * delta)`` in milli-magnitudes, half-even.

    No phase function: at large phase angles the object is
    fainter than this figure, which the payload states.
    """
    if r_au <= 0.0 or delta_au <= 0.0:
        raise refuse("invalid_orbit", "distances must be positive for a magnitude")
    return h_milli + _round_half_even(5000.0 * math.log10(r_au * delta_au))


def _geocentric_radec(
    elements: OrbitalElements, moment: datetime
) -> tuple[float, float, float, float]:
    """(RA, Dec, geocentric AU, heliocentric AU) at one instant."""
    planet = heliocentric_position(elements, moment)
    earth_x, earth_y, earth_z = earth_heliocentric_ecliptic(moment)
    dx, dy, dz = planet.x_au - earth_x, planet.y_au - earth_y, planet.z_au - earth_z
    delta = math.sqrt(dx * dx + dy * dy + dz * dz)
    longitude = math.degrees(math.atan2(dy, dx))
    latitude = math.degrees(math.asin(dz / delta))
    epoch_micro_year = 2_000_000_000 + round(
        (astro.julian_date(moment) - astro.J2000_JD) / 365.25 * 1_000_000
    )
    ra, dec = ecliptic_to_equatorial_degrees(longitude, latitude, epoch_micro_year)
    return ra, dec, delta, planet.distance_au


def geocentric_position(elements: OrbitalElements, moment: datetime) -> GeocentricPosition:
    """Geocentric RA/Dec, distances, elongation, phase, magnitude, motion."""
    ra, dec, delta, r_au = _geocentric_radec(elements, moment)
    sun_ra, sun_dec = astro_bodies.sun_position(moment)
    elongation = astro.angular_separation_degrees(ra, dec, sun_ra, sun_dec)
    cos_phase = (r_au * r_au + delta * delta - 1.0) / (2.0 * r_au * delta)
    phase = math.degrees(math.acos(max(-1.0, min(1.0, cos_phase))))
    before_ra, before_dec, _d1, _r1 = _geocentric_radec(elements, moment - timedelta(hours=1))
    after_ra, after_dec, _d2, _r2 = _geocentric_radec(elements, moment + timedelta(hours=1))
    separation = astro.angular_separation_degrees(before_ra, before_dec, after_ra, after_dec)
    ra_delta = astro.normalize_signed_degrees(after_ra - before_ra)
    ra_rate = ra_delta * math.cos(math.radians(dec)) / 2.0
    dec_rate = (after_dec - before_dec) / 2.0
    return GeocentricPosition(
        ra_deg=ra,
        dec_deg=dec,
        distance_au=delta,
        heliocentric_distance_au=r_au,
        elongation_deg=elongation,
        phase_angle_deg=phase,
        magnitude_milli=predicted_magnitude_milli(elements.h_milli, r_au, delta),
        motion_milli_arcsec_per_hour=_round_half_even(separation * 3600.0 * 1000.0 / 2.0),
        ra_rate_milli_arcsec_per_hour=_round_half_even(ra_rate * 3600.0 * 1000.0),
        dec_rate_milli_arcsec_per_hour=_round_half_even(dec_rate * 3600.0 * 1000.0),
    )


def _longitude_difference_deg(elements: OrbitalElements, moment: datetime) -> float:
    """Geocentric ecliptic longitude of planet minus Sun, signed."""
    planet = heliocentric_position(elements, moment)
    earth_x, earth_y, earth_z = earth_heliocentric_ecliptic(moment)
    planet_lon = math.degrees(math.atan2(planet.y_au - earth_y, planet.x_au - earth_x))
    sun_lon = math.degrees(math.atan2(-earth_y, -earth_x))
    return astro.normalize_signed_degrees(planet_lon - sun_lon)


def find_alignments(
    elements: OrbitalElements, start: datetime, end: datetime
) -> list[dict[str, object]]:
    """Opposition/conjunction instants inside [start, end], approximate.

    Daily samples of the sine of the geocentric ecliptic
    longitude difference from the Sun; each sign change is
    bisected to the minute and classified by the cosine:
    positive is conjunction (same longitude as the Sun),
    negative opposition. Sampling daily cannot miss an
    alignment of a minor planet, whose longitude difference
    moves far slower than a full turn per day.
    """
    alignments: list[dict[str, object]] = []
    step = timedelta(days=1)
    previous_moment = start
    previous_sine = math.sin(math.radians(_longitude_difference_deg(elements, start)))
    moment = start + step
    while moment <= end:
        sine = math.sin(math.radians(_longitude_difference_deg(elements, moment)))
        if sine == 0.0 or (sine < 0.0) != (previous_sine < 0.0):
            low, high = previous_moment, moment
            low_sine = previous_sine
            for _ in range(24):
                middle = low + (high - low) / 2
                middle_sine = math.sin(math.radians(_longitude_difference_deg(elements, middle)))
                if (middle_sine < 0.0) == (low_sine < 0.0):
                    low, low_sine = middle, middle_sine
                else:
                    high = middle
            crossing = low + (high - low) / 2
            difference = _longitude_difference_deg(elements, crossing)
            kind = "conjunction" if math.cos(math.radians(difference)) > 0.0 else "opposition"
            position = geocentric_position(elements, crossing)
            alignments.append(
                {
                    "kind": kind,
                    "at": astro_bodies.format_instant(crossing),
                    "elongation_milli_deg": _round_half_even(position.elongation_deg * 1000.0),
                }
            )
        previous_moment, previous_sine = moment, sine
        moment += step
    return alignments
