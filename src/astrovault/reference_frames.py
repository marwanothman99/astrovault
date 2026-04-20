"""Reference-frame transforms: equatorial, galactic, ecliptic, precession.

Pure spherical astronomy over integer micro-arcsecond positions,
with the constants stated and cited rather than buried. The
equatorial-to-galactic rotation is the J2000 matrix of the
Hipparcos catalogue (ESA 1997; Perryman et al. 1997), the same
matrix astropy's ``Galactic`` frame is built from: it sends the
galactic centre direction (RA 266.405, Dec -28.936) to
``l = 0, b = 0`` and the north galactic pole (RA 192.859508,
Dec +27.128336) to ``b = +90``, and the tests pin both. The
inverse is the transpose, exact for a rotation.

Ecliptic conversion is a rotation about the equinox axis by the
obliquity: 23.4392911 degrees at J2000, decreasing
0.0130042 degrees per Julian century (the linear term the Sun
approximation already uses, now stated once here and shared).
An epoch may be stated for the obliquity of date; nutation is
not applied, so these are mean ecliptic coordinates, and the
payload says mean.

Precession between mean epochs uses the IAU 1976 (Lieske et
al. 1977) angles zeta, z, and theta as cubic polynomials in
Julian centuries from J2000, composed as a rotation matrix and
applied to the unit vector. It is planning-grade: arcsecond
class over decades, degrading over millennia, with no nutation,
aberration, or proper motion -- a target's own motion across
the interval is the operator's to add from the proper-motion
fit. The sign convention is pinned by a known direction: the
fixed J2000 equinox direction expressed in 2050 mean
coordinates sits at positive RA and declination, because the
equinox itself has moved west along the ecliptic.

All transforms round half-even to whole micro-arcseconds at
the boundary. Round-tripping equatorial -> galactic ->
equatorial returns the input to milli-arcsecond class;
the matrix constants carry ten digits, and the tests hold the
implementation to that rather than to a vaguer promise.
"""

from __future__ import annotations

import math

from astrovault import astrometry_common as ac
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_astrometry as va
from astrovault.astro import angular_separation_degrees
from astrovault.coordinates import (
    DEC_MICROARCSEC_MAX,
    MICROARCSEC_PER_DEGREE,
    RA_MICROARCSEC_MAX,
    format_dec_microarcsec,
    format_degrees_microarcsec,
    format_ra_microarcsec,
    parse_dec_microarcsec,
    parse_degrees_microarcsec,
    parse_ra_microarcsec,
)
from astrovault.errors import refuse
from astrovault.store import Store

Vector = tuple[float, float, float]
Matrix = tuple[Vector, Vector, Vector]

# J2000 equatorial -> galactic rotation (Hipparcos, ESA 1997).
GALACTIC_MATRIX: Matrix = (
    (-0.0548755604, -0.8734370902, -0.4838350155),
    (0.4941094279, -0.4448296300, 0.7469822445),
    (-0.8676661490, -0.1980763734, 0.4559837762),
)
OBLIQUITY_J2000_DEG = 23.4392911
OBLIQUITY_RATE_DEG_PER_CENTURY = -0.0130042
J2000_EPOCH_MICRO_YEAR = 2_000_000_000


def obliquity_degrees(epoch_micro_year: int = J2000_EPOCH_MICRO_YEAR) -> float:
    """Mean obliquity of the ecliptic at one decimal epoch."""
    centuries = (epoch_micro_year - J2000_EPOCH_MICRO_YEAR) / 100_000_000.0
    return OBLIQUITY_J2000_DEG + OBLIQUITY_RATE_DEG_PER_CENTURY * centuries


def _unit_vector(longitude_uas: int, latitude_uas: int) -> Vector:
    lon = math.radians(longitude_uas / MICROARCSEC_PER_DEGREE)
    lat = math.radians(latitude_uas / MICROARCSEC_PER_DEGREE)
    return (math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat))


def _lon_lat(vector: Vector) -> tuple[int, int]:
    longitude = math.degrees(math.atan2(vector[1], vector[0])) % 360.0
    latitude = math.degrees(math.asin(max(-1.0, min(1.0, vector[2]))))
    return (
        ac.wrap_ra_microarcsec(ac.round_half_even_float(longitude * MICROARCSEC_PER_DEGREE)),
        ac.round_half_even_float(latitude * MICROARCSEC_PER_DEGREE),
    )


def _apply(matrix: Matrix, vector: Vector) -> Vector:
    return (
        matrix[0][0] * vector[0] + matrix[0][1] * vector[1] + matrix[0][2] * vector[2],
        matrix[1][0] * vector[0] + matrix[1][1] * vector[1] + matrix[1][2] * vector[2],
        matrix[2][0] * vector[0] + matrix[2][1] * vector[1] + matrix[2][2] * vector[2],
    )


def _transpose(matrix: Matrix) -> Matrix:
    return (
        (matrix[0][0], matrix[1][0], matrix[2][0]),
        (matrix[0][1], matrix[1][1], matrix[2][1]),
        (matrix[0][2], matrix[1][2], matrix[2][2]),
    )


def _multiply(left: Matrix, right: Matrix) -> Matrix:
    columns = _transpose(right)
    return tuple(  # type: ignore[return-value]
        tuple(sum(row[k] * column[k] for k in range(3)) for column in columns) for row in left
    )


def equatorial_to_galactic(ra_uas: int, dec_uas: int) -> tuple[int, int]:
    """J2000 equatorial to galactic (l, b), micro-arcseconds."""
    return _lon_lat(_apply(GALACTIC_MATRIX, _unit_vector(ra_uas, dec_uas)))


def galactic_to_equatorial(longitude_uas: int, latitude_uas: int) -> tuple[int, int]:
    """Galactic (l, b) to J2000 equatorial, micro-arcseconds."""
    return _lon_lat(_apply(_transpose(GALACTIC_MATRIX), _unit_vector(longitude_uas, latitude_uas)))


def equatorial_to_ecliptic(
    ra_uas: int, dec_uas: int, epoch_micro_year: int = J2000_EPOCH_MICRO_YEAR
) -> tuple[int, int]:
    """Equatorial to mean ecliptic (longitude, latitude)."""
    obliquity = math.radians(obliquity_degrees(epoch_micro_year))
    cos_e, sin_e = math.cos(obliquity), math.sin(obliquity)
    matrix: Matrix = ((1.0, 0.0, 0.0), (0.0, cos_e, sin_e), (0.0, -sin_e, cos_e))
    return _lon_lat(_apply(matrix, _unit_vector(ra_uas, dec_uas)))


def ecliptic_to_equatorial(
    longitude_uas: int, latitude_uas: int, epoch_micro_year: int = J2000_EPOCH_MICRO_YEAR
) -> tuple[int, int]:
    """Mean ecliptic (longitude, latitude) to equatorial."""
    obliquity = math.radians(obliquity_degrees(epoch_micro_year))
    cos_e, sin_e = math.cos(obliquity), math.sin(obliquity)
    matrix: Matrix = ((1.0, 0.0, 0.0), (0.0, cos_e, -sin_e), (0.0, sin_e, cos_e))
    return _lon_lat(_apply(matrix, _unit_vector(longitude_uas, latitude_uas)))


def ecliptic_to_equatorial_degrees(
    longitude_deg: float, latitude_deg: float, epoch_micro_year: int
) -> tuple[float, float]:
    """Float-degree ecliptic to equatorial; the Sun/Moon shared path."""
    obliquity = math.radians(obliquity_degrees(epoch_micro_year))
    lon, lat = math.radians(longitude_deg), math.radians(latitude_deg)
    ra = math.atan2(
        math.sin(lon) * math.cos(obliquity) - math.tan(lat) * math.sin(obliquity),
        math.cos(lon),
    )
    dec = math.asin(
        math.sin(lat) * math.cos(obliquity) + math.cos(lat) * math.sin(obliquity) * math.sin(lon)
    )
    return math.degrees(ra) % 360.0, math.degrees(dec)


def _rotation_z(angle_rad: float) -> Matrix:
    cos_a, sin_a = math.cos(angle_rad), math.sin(angle_rad)
    return ((cos_a, -sin_a, 0.0), (sin_a, cos_a, 0.0), (0.0, 0.0, 1.0))


def _rotation_y(angle_rad: float) -> Matrix:
    cos_a, sin_a = math.cos(angle_rad), math.sin(angle_rad)
    return ((cos_a, 0.0, sin_a), (0.0, 1.0, 0.0), (-sin_a, 0.0, cos_a))


def _precession_matrix(epoch_micro_year: int) -> Matrix:
    """Rotation taking J2000 mean coordinates to the stated epoch.

    Lieske et al. (1977) angles, composed so a fixed direction's
    coordinates move as the equinox moves west: the J2000
    equinox direction gains positive RA and declination by 2050.
    """
    centuries = (epoch_micro_year - J2000_EPOCH_MICRO_YEAR) / 100_000_000.0
    t = centuries
    zeta_arcsec = (
        (2306.2181 + 1.39656 * t - 0.000139 * t * t) * t
        + (0.30188 - 0.000344 * t) * t * t
        + 0.017998 * t**3
    )
    z_arcsec = zeta_arcsec + (0.79280 + 0.000411 * t) * t * t + 0.000205 * t**3
    theta_arcsec = (
        (2004.3109 - 0.85330 * t - 0.000217 * t * t) * t
        - (0.42665 + 0.000217 * t) * t * t
        - 0.041833 * t**3
    )
    zeta, z, theta = (
        math.radians(value / 3600.0) for value in (zeta_arcsec, z_arcsec, theta_arcsec)
    )
    return _multiply(_rotation_z(z), _multiply(_rotation_y(-theta), _rotation_z(zeta)))


def precess(
    ra_uas: int, dec_uas: int, from_epoch_micro_year: int, to_epoch_micro_year: int
) -> tuple[int, int]:
    """Mean equatorial coordinates precessed between two epochs."""
    matrix = _multiply(
        _precession_matrix(to_epoch_micro_year),
        _transpose(_precession_matrix(from_epoch_micro_year)),
    )
    return _lon_lat(_apply(matrix, _unit_vector(ra_uas, dec_uas)))


def _resolve_axes(
    *,
    longitude_deg: str | int | None,
    latitude_deg: str | int | None,
    longitude_microarcsec: int | None,
    latitude_microarcsec: int | None,
    ra_sexagesimal: str | None,
    dec_sexagesimal: str | None,
    from_frame: str,
) -> tuple[int, int]:
    """One position from decimal/micro-arcsecond/sexagesimal spellings."""
    if ra_sexagesimal is not None or dec_sexagesimal is not None:
        if from_frame != "equatorial":
            raise refuse(
                "sexagesimal_frame",
                "sexagesimal spellings are equatorial RA/Dec; "
                f"use decimal degrees for {from_frame} longitude/latitude",
            )
        if (
            longitude_deg is not None
            or latitude_deg is not None
            or longitude_microarcsec is not None
            or latitude_microarcsec is not None
        ):
            raise refuse("ambiguous_coordinate", "give one spelling per axis, not two")
        if ra_sexagesimal is None or dec_sexagesimal is None:
            raise refuse("coordinate_required", "give both ra and dec sexagesimal")
        return parse_ra_microarcsec(ra_sexagesimal), parse_dec_microarcsec(dec_sexagesimal)
    longitude = _axis(longitude_deg, longitude_microarcsec, "longitude", 0, RA_MICROARCSEC_MAX)
    latitude = _axis(
        latitude_deg, latitude_microarcsec, "latitude", -DEC_MICROARCSEC_MAX, DEC_MICROARCSEC_MAX
    )
    return longitude, latitude


def _axis(
    degrees: str | int | None, microarcsec: int | None, field: str, minimum: int, maximum: int
) -> int:
    if (degrees is None) == (microarcsec is None):
        raise refuse(
            "ambiguous_coordinate" if degrees is not None else "coordinate_required",
            f"give exactly one of {field}_deg or {field}_microarcsec",
        )
    if microarcsec is not None:
        value = vn.require_int(
            microarcsec, f"{field}_microarcsec", minimum=minimum, maximum=maximum
        )
    else:
        value = parse_degrees_microarcsec(degrees, f"{field}_deg")
        if value < minimum or value > maximum:
            raise refuse(
                "out_of_range",
                f"{field} must be between {minimum} and {maximum} micro-arcseconds: {value}",
            )
    return value


def _frame_payload(frame: str, longitude_uas: int, latitude_uas: int) -> dict[str, object]:
    payload: dict[str, object] = {
        "frame": frame,
        "longitude_microarcsec": longitude_uas,
        "latitude_microarcsec": latitude_uas,
        "longitude_deg": format_degrees_microarcsec(longitude_uas),
        "latitude_deg": format_degrees_microarcsec(latitude_uas),
    }
    if frame == "equatorial":
        payload["ra_microarcsec"] = longitude_uas
        payload["dec_microarcsec"] = latitude_uas
        payload["ra_sexagesimal"] = format_ra_microarcsec(longitude_uas)
        payload["dec_sexagesimal"] = format_dec_microarcsec(latitude_uas)
    return payload


def convert_position(
    store: Store,
    *,
    from_frame: str,
    to_frame: str,
    longitude_deg: str | int | None = None,
    latitude_deg: str | int | None = None,
    longitude_microarcsec: int | None = None,
    latitude_microarcsec: int | None = None,
    ra_sexagesimal: str | None = None,
    dec_sexagesimal: str | None = None,
    epoch: str | int | None = None,
    epoch_micro_year: int | None = None,
) -> dict[str, object]:
    """Convert one position between equatorial/galactic/ecliptic frames."""
    from_frame = vt.require_choice(from_frame, va.FRAME_NAMES, "from_frame")
    to_frame = vt.require_choice(to_frame, va.FRAME_NAMES, "to_frame")
    epoch_value = ac.optional_epoch(epoch, epoch_micro_year) or J2000_EPOCH_MICRO_YEAR
    longitude, latitude = _resolve_axes(
        longitude_deg=longitude_deg,
        latitude_deg=latitude_deg,
        longitude_microarcsec=longitude_microarcsec,
        latitude_microarcsec=latitude_microarcsec,
        ra_sexagesimal=ra_sexagesimal,
        dec_sexagesimal=dec_sexagesimal,
        from_frame=from_frame,
    )
    if from_frame == "galactic":
        ra, dec = galactic_to_equatorial(longitude, latitude)
    elif from_frame == "ecliptic":
        ra, dec = ecliptic_to_equatorial(longitude, latitude, epoch_value)
    else:
        ra, dec = longitude, latitude
    if to_frame == "galactic":
        out_longitude, out_latitude = equatorial_to_galactic(ra, dec)
    elif to_frame == "ecliptic":
        out_longitude, out_latitude = equatorial_to_ecliptic(ra, dec, epoch_value)
    else:
        out_longitude, out_latitude = ra, dec
    return {
        "from": _frame_payload(from_frame, longitude, latitude),
        "to": _frame_payload(to_frame, out_longitude, out_latitude),
        "epoch": vn.format_micro(epoch_value),
        "accuracy": "J2000 galactic matrix (Hipparcos); mean ecliptic, "
        "no nutation; equatorial input taken as J2000 mean",
    }


def precess_position(
    store: Store,
    *,
    ra_deg: str | int | None = None,
    dec_deg: str | int | None = None,
    ra_microarcsec: int | None = None,
    dec_microarcsec: int | None = None,
    ra_sexagesimal: str | None = None,
    dec_sexagesimal: str | None = None,
    from_epoch: str | int | None = None,
    from_epoch_micro_year: int | None = None,
    to_epoch: str | int | None = None,
    to_epoch_micro_year: int | None = None,
) -> dict[str, object]:
    """Precess one mean equatorial position between decimal epochs."""
    ra, dec = _resolve_axes(
        longitude_deg=ra_deg,
        latitude_deg=dec_deg,
        longitude_microarcsec=ra_microarcsec,
        latitude_microarcsec=dec_microarcsec,
        ra_sexagesimal=ra_sexagesimal,
        dec_sexagesimal=dec_sexagesimal,
        from_frame="equatorial",
    )
    start = ac.optional_epoch(from_epoch, from_epoch_micro_year) or J2000_EPOCH_MICRO_YEAR
    end = ac.parse_epoch(to_epoch, to_epoch_micro_year)
    out_ra, out_dec = precess(ra, dec, start, end)
    shift_arcsec = (
        angular_separation_degrees(
            ra / MICROARCSEC_PER_DEGREE,
            dec / MICROARCSEC_PER_DEGREE,
            out_ra / MICROARCSEC_PER_DEGREE,
            out_dec / MICROARCSEC_PER_DEGREE,
        )
        * 3600.0
    )
    return {
        "from_epoch": vn.format_micro(start),
        "to_epoch": vn.format_micro(end),
        "input": _frame_payload("equatorial", ra, dec),
        "output": _frame_payload("equatorial", out_ra, out_dec),
        "shift_milli_arcsec": ac.round_half_even_float(shift_arcsec * 1000),
        "accuracy": "IAU 1976 (Lieske) mean precession; no nutation, "
        "aberration, or proper motion; arcsecond class over decades",
    }
