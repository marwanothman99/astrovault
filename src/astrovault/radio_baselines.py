"""Baseline geometry and uv coordinates from ENU positions.

A baseline is the difference of two antenna positions, stated
in exact milli-metres: east, north, and up components are
integer subtractions, the squared length is an exact integer
count of square milli-metres, and the length itself rounds to
the nearest milli-metre at the reporting boundary. Minimum and
maximum baselines are chosen by the exact squared length, so
two baselines whose rounded lengths tie still order truthfully.

Uv coordinates rotate the baseline into the plane perpendicular
to the source direction. With site latitude ``phi``, source
declination ``delta``, and hour angle ``H``, the source unit
vector in east/north/up components is::

    s = (-cos(delta) sin(H),
         sin(delta) cos(phi) - cos(delta) cos(H) sin(phi),
         sin(delta) sin(phi) + cos(delta) cos(H) cos(phi))

The u axis points east on the sky (increasing right ascension)
and the v axis north (increasing declination)::

    e_u = (cos(H), -sin(H) sin(phi), sin(H) cos(phi))
    e_v = (sin(delta) sin(H),
           cos(delta) cos(phi) + sin(delta) cos(H) sin(phi),
           cos(delta) sin(phi) - sin(delta) cos(H) cos(phi))

so ``(e_u, e_v, s)`` is right-handed and ``u = b . e_u``,
``v = b . e_v``, ``w = b . s`` for baseline ``b`` in metres.
Dividing by the wavelength ``lambda = c / frequency`` with the
exact defined speed of light gives u, v, w in wavelengths.
These are geometric coordinates for a stated latitude: no
precession, nutation, aberration, Earth-orientation, or
relativistic correction is applied, and the coverage report
names that approximation instead of implying an astrometric
solution. Hour angle and declination enter as exact
milli-hours and milli-degrees; trigonometry is float inside
the rotation and rounds to milli-wavelengths on the way out.

Sign conventions worth pinning down
-----------------------------------
A baseline points from the alphabetically first antenna to
the second, so swapping membership order never flips a sign;
the conjugate uv point carries the opposite sign explicitly
in coverage counts. East is positive toward increasing hour
angle at transit, which is why the u axis at hour angle zero
is the east component itself and a purely east baseline
traces the familiar ellipse as the source crosses the sky.
Declination foreshortening appears through the rotation, not
through a correction factor applied afterwards, so an
equatorial array watching a polar source and a polar array
watching an equatorial source are the same code path with
different stated angles. The w component is computed even
though coverage metrics use only u and v, because a caller
checking coplanarity or delay needs the third coordinate and
recomputing it elsewhere would invite a second convention.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import combinations

# Exact defined speed of light, metres per second.
SPEED_OF_LIGHT_M_S = 299_792_458
# Arcseconds per radian, the synthesised-beam approximation factor.
ARCSEC_PER_RADIAN = 206_265


@dataclass(frozen=True)
class AntennaPosition:
    """One member dish as geometry sees it: code, site, ENU milli-metres."""

    code: str
    site_code: str
    status: str
    east_milli_m: int
    north_milli_m: int
    up_milli_m: int


@dataclass(frozen=True)
class Baseline:
    """One antenna pair's exact ENU difference and derived length."""

    antenna_a: str
    antenna_b: str
    east_milli_m: int
    north_milli_m: int
    up_milli_m: int

    @property
    def length_squared_milli_m2(self) -> int:
        """Exact squared length in square milli-metres."""
        return self.east_milli_m**2 + self.north_milli_m**2 + self.up_milli_m**2

    @property
    def length_milli_m(self) -> int:
        """Length rounded to the nearest milli-metre, exactly."""
        squared = self.length_squared_milli_m2
        root = math.isqrt(squared)
        return root + 1 if squared - root * root > root else root


def baselines_of(positions: list[AntennaPosition]) -> list[Baseline]:
    """Every pair baseline, antennas ordered by code, pairs in order.

    The count is ``n(n-1)/2`` by construction; ordering by code
    makes the pair list deterministic regardless of the order
    membership rows were added in.
    """
    ordered = sorted(positions, key=lambda item: item.code)
    return [
        Baseline(
            antenna_a=first.code,
            antenna_b=second.code,
            east_milli_m=second.east_milli_m - first.east_milli_m,
            north_milli_m=second.north_milli_m - first.north_milli_m,
            up_milli_m=second.up_milli_m - first.up_milli_m,
        )
        for first, second in combinations(ordered, 2)
    ]


def baseline_extremes(baselines: list[Baseline]) -> tuple[Baseline | None, Baseline | None]:
    """Shortest and longest baseline by exact squared length."""
    if not baselines:
        return None, None
    shortest = min(baselines, key=lambda item: item.length_squared_milli_m2)
    longest = max(baselines, key=lambda item: item.length_squared_milli_m2)
    return shortest, longest


def uvw_wavelengths(
    baseline: Baseline,
    *,
    latitude_milli_deg: int,
    declination_milli_deg: int,
    hour_angle_milli_hours: int,
    frequency_milli_mhz: int,
) -> tuple[float, float, float]:
    """One baseline's (u, v, w) in wavelengths at one hour angle.

    The rotation is the documented east/north/up to sky-plane
    transform in the module docstring; the wavelength divides
    the exact speed of light by the stated frequency, where
    milli-megahertz are kilohertz, so hertz are milli-MHz
    times one thousand.
    """
    phi = math.radians(latitude_milli_deg / 1000)
    delta = math.radians(declination_milli_deg / 1000)
    hour = math.radians(hour_angle_milli_hours / 1000 * 15)
    sin_phi, cos_phi = math.sin(phi), math.cos(phi)
    sin_delta, cos_delta = math.sin(delta), math.cos(delta)
    sin_hour, cos_hour = math.sin(hour), math.cos(hour)
    east = baseline.east_milli_m / 1000
    north = baseline.north_milli_m / 1000
    up = baseline.up_milli_m / 1000
    u_metres = east * cos_hour - north * sin_hour * sin_phi + up * sin_hour * cos_phi
    v_metres = (
        east * sin_delta * sin_hour
        + north * (cos_delta * cos_phi + sin_delta * cos_hour * sin_phi)
        + up * (cos_delta * sin_phi - sin_delta * cos_hour * cos_phi)
    )
    w_metres = (
        -east * cos_delta * sin_hour
        + north * (sin_delta * cos_phi - cos_delta * cos_hour * sin_phi)
        + up * (sin_delta * sin_phi + cos_delta * cos_hour * cos_phi)
    )
    scale = frequency_milli_mhz * 1000 / SPEED_OF_LIGHT_M_S
    return u_metres * scale, v_metres * scale, w_metres * scale


def beam_milli_arcsec(max_uv_radius_wavelengths: float) -> int | None:
    """Synthesised-beam approximation ``206265 / max_uv`` arcseconds.

    Returned in milli-arcseconds, or ``None`` when the longest
    projected baseline is zero and no beam can be stated. This
    is the diffraction scale of the longest baseline, not a
    fitted point-spread function: weighting, tapering, and
    declination foreshortening of the actual beam are the
    imager's business, and the report says so.
    """
    if max_uv_radius_wavelengths <= 0:
        return None
    return round(ARCSEC_PER_RADIAN * 1000 / max_uv_radius_wavelengths)
