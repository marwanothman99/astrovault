"""Gnomonic WCS transforms: known offsets, round-trips, footprint."""

import math

import pytest

from astrovault import astrometry_common as ac
from astrovault.coordinates import MICROARCSEC_PER_DEGREE as UAS
from astrovault.errors import StateError, ValidationError
from astrovault.wcs import WcsSolution
from tests.conftest import raises_code

CENTRE_RA = 180 * UAS
CENTRE_DEC = -30 * UAS


def make_wcs(**overrides: int) -> WcsSolution:
    values = {
        "centre_ra_microarcsec": CENTRE_RA,
        "centre_dec_microarcsec": CENTRE_DEC,
        "reference_pixel_x_milli": 2_000_000,
        "reference_pixel_y_milli": 2_000_000,
        "plate_scale_milli_arcsec_per_pixel": 250,
        "rotation_milli_deg": 0,
        "image_width_pixels": 4000,
        "image_height_pixels": 4000,
    }
    values.update(overrides)
    return WcsSolution(**values)  # type: ignore[arg-type]


def test_reference_pixel_is_the_field_centre_exactly() -> None:
    assert make_wcs().pixel_to_sky(2_000_000, 2_000_000) == (CENTRE_RA, CENTRE_DEC)
    assert make_wcs().sky_to_pixel(CENTRE_RA, CENTRE_DEC) == (2_000_000, 2_000_000)


def test_east_pixel_at_equator_matches_atan_tangent_offset() -> None:
    # 1 arcsec/pixel, 3600 pixels east: xi = 1 deg of tangent
    # plane, so the RA offset is atan(1 deg in radians), a hair
    # under a degree -- the gnomonic compression, computed here
    # independently of the module's spherical trigonometry.
    wcs = make_wcs(
        centre_dec_microarcsec=0,
        plate_scale_milli_arcsec_per_pixel=1000,
        reference_pixel_x_milli=0,
        reference_pixel_y_milli=0,
    )
    ra, dec = wcs.pixel_to_sky(3_600_000, 0)
    expected = CENTRE_RA + round(math.degrees(math.atan(math.radians(1.0))) * UAS)
    assert abs(ra - expected) <= 2
    assert dec == 0


def test_north_pixel_moves_declination_only_at_zero_rotation() -> None:
    wcs = make_wcs(plate_scale_milli_arcsec_per_pixel=1000)
    ra, dec = wcs.pixel_to_sky(2_000_000, 2_000_000 + 1_800_000)
    assert ra == CENTRE_RA
    # eta = 0.5 deg tangent; dec = centre + atan-ish compression
    # along the meridian, slightly less than half a degree.
    assert CENTRE_DEC + UAS // 2 - 100_000 < dec < CENTRE_DEC + UAS // 2


def test_quarter_turn_rotation_points_pixel_x_north() -> None:
    wcs = make_wcs(rotation_milli_deg=90_000, plate_scale_milli_arcsec_per_pixel=1000)
    ra, dec = wcs.pixel_to_sky(2_000_000 + 1_800_000, 2_000_000)
    assert ra == CENTRE_RA
    assert dec > CENTRE_DEC + UAS // 3


@pytest.mark.parametrize(
    "centre_ra,centre_dec,rotation",
    [
        (180 * UAS, -30 * UAS, 0),
        (359 * UAS + UAS * 9 // 10, 10 * UAS, 37_500),
        (10 * UAS, 89 * UAS, -123_000),
        (270 * UAS, -89 * UAS, 179_000),
        (0, 0, 45_000),
    ],
)
def test_pixel_sky_round_trip_within_a_milli_pixel(
    centre_ra: int, centre_dec: int, rotation: int
) -> None:
    wcs = make_wcs(
        centre_ra_microarcsec=centre_ra,
        centre_dec_microarcsec=centre_dec,
        rotation_milli_deg=rotation,
    )
    for x_milli, y_milli in (
        (500, 500),
        (4_000_500, 500),
        (1_234_567, 3_876_543),
        (500, 4_000_500),
    ):
        ra, dec = wcs.pixel_to_sky(x_milli, y_milli)
        back_x, back_y = wcs.sky_to_pixel(ra, dec)
        assert abs(back_x - x_milli) <= 2, (x_milli, back_x)
        assert abs(back_y - y_milli) <= 2, (y_milli, back_y)


def test_sky_behind_tangent_plane_is_refused() -> None:
    wcs = make_wcs(centre_dec_microarcsec=0)
    with raises_code(StateError, "behind_tangent_plane", exit_code=1):
        wcs.sky_to_pixel(0, 0)  # antipode of the 180 deg centre


def test_footprint_corners_centre_and_area() -> None:
    # 3600x3600 pixels at 1 arcsec/pixel: planar area exactly
    # one square degree; the spherical area a shade less.
    wcs = make_wcs(
        centre_dec_microarcsec=0,
        plate_scale_milli_arcsec_per_pixel=1000,
        reference_pixel_x_milli=1_800_500,
        reference_pixel_y_milli=1_800_500,
        image_width_pixels=3600,
        image_height_pixels=3600,
    )
    report = wcs.footprint()
    corners = report["corners"]
    assert isinstance(corners, list) and len(corners) == 4
    assert report["planar_area_micro_sq_deg"] == 1_000_000
    area = report["area_micro_sq_deg"]
    assert isinstance(area, int) and 999_000 < area < 1_000_000
    centre = report["image_centre"]
    assert isinstance(centre, dict)
    assert centre["ra_microarcsec"] == CENTRE_RA and centre["dec_microarcsec"] == 0
    # Corner order is pixel order: SW, SE, NE, NW at rotation 0.
    assert corners[0]["dec_microarcsec"] < 0 < corners[2]["dec_microarcsec"]  # type: ignore[operator]
    assert corners[0]["ra_microarcsec"] < CENTRE_RA < corners[1]["ra_microarcsec"]  # type: ignore[operator]


def test_tangent_offsets_rotate_and_scale() -> None:
    wcs = make_wcs(rotation_milli_deg=90_000, plate_scale_milli_arcsec_per_pixel=2000)
    xi, eta = wcs.tangent_offsets_arcsec(2_000_000 + 100_000, 2_000_000)
    assert abs(xi) < 1e-9
    assert eta == pytest.approx(200.0)  # 100 px * 2 arcsec, pointing north


def test_common_parsers_exact_units_and_refusals() -> None:
    assert ac.parse_epoch("2027.5", None) == 2_027_500_000
    assert ac.parse_epoch(None, 2_000_000_000) == 2_000_000_000
    assert ac.parse_plate_scale("0.25", None) == 250
    assert ac.parse_rotation("-12.5", None) == -12_500
    assert ac.parse_offset("1.5", None, "ra_offset") == 1_500_000
    assert ac.parse_pixel("2048.5", None, "x") == 2_048_500
    with raises_code(ValidationError, "ambiguous_quantity"):
        ac.parse_epoch("2027.5", 2_027_500_000)
    with raises_code(ValidationError, "out_of_range"):
        ac.parse_epoch("1700", None)
    with raises_code(ValidationError, "out_of_range"):
        ac.parse_rotation("-180", None)  # -180 excluded, +180 admitted
    assert ac.parse_rotation("180", None) == 180_000
    with raises_code(ValidationError, "fractional_milli"):
        ac.parse_rms("0.0001", None)


def test_nominal_and_offset_conversion_wraps_ra() -> None:
    target = {"ra_deg": 359.999, "dec_deg": 0.0}
    nominal = ac.nominal_microarcsec(target)  # type: ignore[arg-type]
    east, north = ac.offsets_from_absolute(nominal, UAS // 1000, UAS // 100)
    # From 359.999 deg to 0.001 deg is +0.002 deg east, not -359.998.
    assert east == pytest.approx(0.002 * UAS, abs=2)
    assert north == UAS // 100
    ra, dec = ac.absolute_from_offsets(nominal, east, north)
    assert ra == pytest.approx(UAS // 1000, abs=2)
    assert dec == UAS // 100


def test_offset_at_pole_refused_and_dec_past_pole_refused() -> None:
    polar = (0, 90 * UAS - UAS // 20)
    with raises_code(ValidationError, "offset_at_pole"):
        ac.absolute_from_offsets(polar, 1000, 0)
    with raises_code(ValidationError, "out_of_range"):
        ac.absolute_from_offsets((0, 89 * UAS), 0, 2 * UAS)


def test_east_offset_carries_cosine_factor() -> None:
    nominal = (180 * UAS, 60 * UAS)
    east, _north = ac.offsets_from_absolute(nominal, 181 * UAS, 60 * UAS)
    # One degree of RA at dec 60 is half a degree of arc.
    assert east == pytest.approx(UAS // 2, abs=2)
