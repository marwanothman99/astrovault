"""WCS-like tangent-plane transforms: pixel <-> sky, footprint, area.

One astrometric solution is a gnomonic (tangent-plane)
projection stated in exact integers -- centre in
micro-arcseconds, reference pixel in milli-pixels, plate scale
in milli-arcseconds per pixel, rotation in milli-degrees -- and
this module is the pure mathematics that reads it. No distortion
terms: a solution whose residuals need a polynomial is a
different instrument's problem, and pretending a linear model
fits it would store a confident lie. The RMS and matched-star
count on the row are how an operator judges whether the linear
model was honest for this frame.

Convention, stated once
-----------------------
Pixel coordinates are FITS-like: pixel centres at integer
coordinates, the image spanning ``[0.5, width + 0.5]`` in x and
``[0.5, height + 0.5]`` in y. At rotation zero, increasing x
points east (increasing RA) and increasing y points north
(increasing Dec) -- the mathematical orientation, not the
detector-readout orientation; a camera whose readout runs the
other way records the rotation that says so, near 180 degrees.
Rotation ``theta`` turns the pixel axes counter-clockwise on
the sky as seen looking up at it (east left, north up): the
tangent-plane offsets are ``xi = s (cos t dx - sin t dy)`` and
``eta = s (sin t dx + cos t dy)`` for pixel offsets ``dx, dy``
from the reference pixel and plate scale ``s``.

The projection is the standard gnomonic pair (Calabretta &
Greisen 2002, ``TAN``): intermediate world coordinates
``xi, eta`` in radians, ``rho = sqrt(xi^2 + eta^2)``,
``c = atan(rho)``, then spherical trigonometry about the field
centre. The inverse refuses positions ninety degrees or more
from the centre: they lie behind the tangent plane, where the
projection folds the sky back over itself and a pixel answer
would be a fabrication. Round-tripping a pixel through sky and
back returns it to within a milli-pixel across any field a
real camera covers; the tests pin that at several rotations,
scales, and declinations including near the pole, where RA
wraps and the tangent plane earns its keep.

Footprint and area
------------------
The footprint is the four image corners projected to the sky,
in pixel order, plus the image-centre position. Area is the
spherical polygon area -- summed spherical excess of the four
triangles the field centre makes with each edge, by the
numerically stable ``atan2`` form -- reported in
micro-square-degrees beside the naive planar product
``width * height * scale^2``. The two agree for narrow fields
and diverge honestly for wide ones; reporting both keeps the
projection's curvature visible instead of rounding it away.
Everything here is deterministic: same integers in, same
integers out, on every platform IEEE-754 and libm agree on.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from astrovault.astrometry_common import round_half_even_float, sky_payload, wrap_ra_microarcsec
from astrovault.coordinates import MICROARCSEC_PER_DEGREE
from astrovault.errors import state
from astrovault.store import Row

ARCSEC_PER_RADIAN = 206_264.80624709636
MICROARCSEC_PER_RADIAN = ARCSEC_PER_RADIAN * 1_000_000


@dataclass(frozen=True)
class WcsSolution:
    """One solution's transform integers, lifted from its row."""

    centre_ra_microarcsec: int
    centre_dec_microarcsec: int
    reference_pixel_x_milli: int
    reference_pixel_y_milli: int
    plate_scale_milli_arcsec_per_pixel: int
    rotation_milli_deg: int
    image_width_pixels: int
    image_height_pixels: int

    @classmethod
    def from_row(cls, row: Row) -> WcsSolution:
        """The transform integers of a stored solution row."""
        return cls(
            centre_ra_microarcsec=int(row["centre_ra_microarcsec"]),
            centre_dec_microarcsec=int(row["centre_dec_microarcsec"]),
            reference_pixel_x_milli=int(row["reference_pixel_x_milli"]),
            reference_pixel_y_milli=int(row["reference_pixel_y_milli"]),
            plate_scale_milli_arcsec_per_pixel=int(row["plate_scale_milli_arcsec_per_pixel"]),
            rotation_milli_deg=int(row["rotation_milli_deg"]),
            image_width_pixels=int(row["image_width_pixels"]),
            image_height_pixels=int(row["image_height_pixels"]),
        )

    def _centre_radians(self) -> tuple[float, float]:
        return (
            math.radians(self.centre_ra_microarcsec / MICROARCSEC_PER_DEGREE),
            math.radians(self.centre_dec_microarcsec / MICROARCSEC_PER_DEGREE),
        )

    def tangent_offsets_arcsec(self, x_milli: int, y_milli: int) -> tuple[float, float]:
        """East/north tangent-plane offsets (arcsec) of one pixel."""
        dx = (x_milli - self.reference_pixel_x_milli) / 1000.0
        dy = (y_milli - self.reference_pixel_y_milli) / 1000.0
        theta = math.radians(self.rotation_milli_deg / 1000.0)
        scale = self.plate_scale_milli_arcsec_per_pixel / 1000.0
        xi = scale * (math.cos(theta) * dx - math.sin(theta) * dy)
        eta = scale * (math.sin(theta) * dx + math.cos(theta) * dy)
        return xi, eta

    def pixel_to_sky(self, x_milli: int, y_milli: int) -> tuple[int, int]:
        """Sky position (micro-arcseconds) of one pixel, gnomonic."""
        xi_arcsec, eta_arcsec = self.tangent_offsets_arcsec(x_milli, y_milli)
        xi, eta = xi_arcsec / ARCSEC_PER_RADIAN, eta_arcsec / ARCSEC_PER_RADIAN
        ra0, dec0 = self._centre_radians()
        rho = math.hypot(xi, eta)
        if rho == 0.0:
            return self.centre_ra_microarcsec, self.centre_dec_microarcsec
        c = math.atan(rho)
        sin_c, cos_c = math.sin(c), math.cos(c)
        dec = math.asin(cos_c * math.sin(dec0) + eta * sin_c * math.cos(dec0) / rho)
        ra = ra0 + math.atan2(
            xi * sin_c, rho * math.cos(dec0) * cos_c - eta * math.sin(dec0) * sin_c
        )
        return (
            wrap_ra_microarcsec(round_half_even_float(math.degrees(ra) * MICROARCSEC_PER_DEGREE)),
            round_half_even_float(math.degrees(dec) * MICROARCSEC_PER_DEGREE),
        )

    def sky_to_pixel(self, ra_microarcsec: int, dec_microarcsec: int) -> tuple[int, int]:
        """Pixel (milli-pixels) of one sky position; inverse gnomonic.

        Refused at ninety degrees or more from the field centre,
        behind the tangent plane, where no pixel honestly answers.
        """
        ra0, dec0 = self._centre_radians()
        ra = math.radians(ra_microarcsec / MICROARCSEC_PER_DEGREE)
        dec = math.radians(dec_microarcsec / MICROARCSEC_PER_DEGREE)
        cos_c = math.sin(dec0) * math.sin(dec) + math.cos(dec0) * math.cos(dec) * math.cos(ra - ra0)
        if cos_c <= 0.0:
            raise state(
                "behind_tangent_plane",
                "position is 90 deg or more from the field centre; "
                "the tangent plane does not reach it",
            )
        xi = math.cos(dec) * math.sin(ra - ra0) / cos_c * ARCSEC_PER_RADIAN
        eta = (
            (math.cos(dec0) * math.sin(dec) - math.sin(dec0) * math.cos(dec) * math.cos(ra - ra0))
            / cos_c
            * ARCSEC_PER_RADIAN
        )
        theta = math.radians(self.rotation_milli_deg / 1000.0)
        scale = self.plate_scale_milli_arcsec_per_pixel / 1000.0
        dx = (math.cos(theta) * xi + math.sin(theta) * eta) / scale
        dy = (-math.sin(theta) * xi + math.cos(theta) * eta) / scale
        return (
            self.reference_pixel_x_milli + round_half_even_float(dx * 1000.0),
            self.reference_pixel_y_milli + round_half_even_float(dy * 1000.0),
        )

    def footprint(self) -> dict[str, object]:
        """Corners, image centre, and spherical area of the field."""
        width, height = self.image_width_pixels, self.image_height_pixels
        corner_pixels = (
            (500, 500),
            ((width * 1000) + 500, 500),
            ((width * 1000) + 500, (height * 1000) + 500),
            (500, (height * 1000) + 500),
        )
        corners = []
        for x_milli, y_milli in corner_pixels:
            ra, dec = self.pixel_to_sky(x_milli, y_milli)
            corners.append({"x_milli": x_milli, "y_milli": y_milli, **sky_payload(ra, dec)})
        centre_x = (width + 1) * 500
        centre_y = (height + 1) * 500
        centre_ra, centre_dec = self.pixel_to_sky(centre_x, centre_y)
        area = self._spherical_area_sq_deg(corners)
        planar = (
            width * height * (self.plate_scale_milli_arcsec_per_pixel / 1000.0) ** 2 / 3600.0**2
        )
        return {
            "corners": corners,
            "image_centre": {
                "x_milli": centre_x,
                "y_milli": centre_y,
                **sky_payload(centre_ra, centre_dec),
            },
            "field_centre": sky_payload(self.centre_ra_microarcsec, self.centre_dec_microarcsec),
            "area_micro_sq_deg": round_half_even_float(area * 1_000_000),
            "area_sq_deg": f"{area:.6f}",
            "planar_area_micro_sq_deg": round_half_even_float(planar * 1_000_000),
            "projection": "gnomonic (TAN), no distortion terms",
        }

    def _spherical_area_sq_deg(self, corners: list[dict[str, object]]) -> float:
        """Spherical polygon area via centre-fan spherical excess."""
        centre = _unit_vector(self.centre_ra_microarcsec, self.centre_dec_microarcsec)
        vectors = []
        for corner in corners:
            corner_ra, corner_dec = corner["ra_microarcsec"], corner["dec_microarcsec"]
            assert isinstance(corner_ra, int) and isinstance(corner_dec, int)  # noqa: S101
            vectors.append(_unit_vector(corner_ra, corner_dec))
        steradians = 0.0
        for index, first in enumerate(vectors):
            second = vectors[(index + 1) % len(vectors)]
            steradians += _triangle_excess(centre, first, second)
        return steradians * (180.0 / math.pi) ** 2


def _unit_vector(ra_microarcsec: int, dec_microarcsec: int) -> tuple[float, float, float]:
    ra = math.radians(ra_microarcsec / MICROARCSEC_PER_DEGREE)
    dec = math.radians(dec_microarcsec / MICROARCSEC_PER_DEGREE)
    return (
        math.cos(dec) * math.cos(ra),
        math.cos(dec) * math.sin(ra),
        math.sin(dec),
    )


def _triangle_excess(
    a: tuple[float, float, float],
    b: tuple[float, float, float],
    c: tuple[float, float, float],
) -> float:
    """Spherical excess (steradians) of triangle a-b-c, stable form."""
    cross = (
        b[1] * c[2] - b[2] * c[1],
        b[2] * c[0] - b[0] * c[2],
        b[0] * c[1] - b[1] * c[0],
    )
    numerator = abs(a[0] * cross[0] + a[1] * cross[1] + a[2] * cross[2])
    denominator = (
        1.0
        + a[0] * b[0]
        + a[1] * b[1]
        + a[2] * b[2]
        + b[0] * c[0]
        + b[1] * c[1]
        + b[2] * c[2]
        + c[0] * a[0]
        + c[1] * a[1]
        + c[2] * a[2]
    )
    return 2.0 * math.atan2(numerator, denominator)
