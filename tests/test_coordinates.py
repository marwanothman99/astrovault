"""Exact sky-coordinate parsing/formatting (micro-arcseconds)."""

import pytest

from astrovault.coordinates import (
    SkyPosition,
    format_dec_microarcsec,
    format_degrees_microarcsec,
    format_ra_microarcsec,
    parse_dec_microarcsec,
    parse_degrees_microarcsec,
    parse_ra_microarcsec,
    resolve_sky_position,
)
from astrovault.errors import ValidationError
from tests.conftest import raises_code


def test_ra_sexagesimal_exact_values() -> None:
    cases = [
        ("00:00:00", 0),
        ("00:00:00.01", 150_000),
        ("00:00:01", 15_000_000),
        ("00:01:00", 900_000_000),
        ("01:00:00", 54_000_000_000),
        ("06:30:15.50", 351_232_500_000),
        ("12:00:00", 648_000_000_000),
        ("18:45:30.25", 1_012_953_750_000),
        ("23:59:59.99", 1_295_999_850_000),
    ]
    for text, expected in cases:
        assert parse_ra_microarcsec(text) == expected, text
        assert format_ra_microarcsec(expected) == (text if "." in text else text + ".00"), text


def test_dec_sexagesimal_exact_values() -> None:
    cases = [
        ("+00:00:00", 0),
        ("-00:00:00.1", -100_000),
        ("+00:00:01", 1_000_000),
        ("-00:01:00", -60_000_000),
        ("+10:30:00", 37_800_000_000),
        ("-30:15:30.5", -108_930_500_000),
        ("+45:00:00", 162_000_000_000),
        ("-89:59:59.9", -323_999_900_000),
        ("+90:00:00", 324_000_000_000),
        ("-90:00:00", -324_000_000_000),
    ]
    for text, expected in cases:
        assert parse_dec_microarcsec(text) == expected, text
    assert format_dec_microarcsec(-108_930_500_000) == "-30:15:30.5"
    assert format_dec_microarcsec(324_000_000_000) == "+90:00:00.0"
    assert format_dec_microarcsec(-324_000_000_000) == "-90:00:00.0"


def test_decimal_degrees_exact_values() -> None:
    cases = [
        ("0", 0),
        ("0.000001", 3_600),
        ("0.00000001", 36),
        ("1.5", 5_400_000_000),
        ("-0.25", -900_000_000),
        ("10.12345678", 36_444_444_408),
        ("180", 648_000_000_000),
        ("-90", -324_000_000_000),
        (45, 162_000_000_000),
        (-45, -162_000_000_000),
    ]
    for text, expected in cases:
        assert parse_degrees_microarcsec(text, "ra_deg") == expected, text


def test_decimal_degrees_refusals() -> None:
    for bad in (1.5, True, None):
        with raises_code(ValidationError, "invalid_decimal", 2):
            parse_degrees_microarcsec(bad, "ra_deg")  # type: ignore[arg-type]
    for bad in ("", "north", "1.2.3", "NaN", "inf", "-inf"):
        with raises_code(ValidationError, "invalid_decimal", 2):
            parse_degrees_microarcsec(bad, "dec_deg")
    with raises_code(ValidationError, "fractional_microarcsec", 2):
        parse_degrees_microarcsec("0.000000001", "ra_deg")
    # A programming error is not disguised as a validation refusal:
    # only Decimal's InvalidOperation is narrowed to ValidationError.
    with pytest.raises(AttributeError):
        parse_degrees_microarcsec(["1.5"], "ra_deg")  # type: ignore[arg-type]


def test_sexagesimal_refusals() -> None:
    for bad in ("24:00:00", "12:60:00", "12:00:60", "12:00", "12-00-00", ""):
        with raises_code(ValidationError, "invalid_sexagesimal", 2):
            parse_ra_microarcsec(bad)
    for bad in ("+90:00:00.1", "-90:00:01", "91:00:00", "+10:60:00", "10:00"):
        with raises_code(ValidationError, "invalid_sexagesimal", 2):
            parse_dec_microarcsec(bad)
    assert parse_ra_microarcsec("12:00:00.0001") == 648_000_001_500
    with raises_code(ValidationError, "invalid_sexagesimal", 2):
        parse_ra_microarcsec("12:00:00.0000001")  # finer than micro-arcsec
    with raises_code(ValidationError, "invalid_sexagesimal", 2):
        parse_dec_microarcsec("+10:00:00.0000001")  # finer than micro-arcsec


def test_display_degrees_rounding() -> None:
    cases = [
        (0, "0"),
        (3_600, "0.000001"),
        (1_800, "0"),  # half-even down to even zero
        (5_400, "0.000002"),  # 1.5 microdegrees -> even 2
        (-1_800, "0"),
        (-5_400, "-0.000002"),
        (648_000_000_000, "180"),
        (-108_000_000_000, "-30"),
        (37_800_000_000, "10.5"),
        (-900_000_000, "-0.25"),
        (1_295_999_998_200, "360"),
        (-323_999_998_200, "-90"),
    ]
    for microarcsec, expected in cases:
        assert format_degrees_microarcsec(microarcsec) == expected, microarcsec


def test_resolve_sky_position_spelling_mix() -> None:
    resolved = resolve_sky_position(SkyPosition(ra_deg="90", dec_sexagesimal="-30:00:00"))
    assert resolved == {"ra_microarcsec": 324_000_000_000, "dec_microarcsec": -108_000_000_000}
    resolved = resolve_sky_position(
        SkyPosition(ra_sexagesimal="06:00:00", dec_microarcsec=36_000_000_000)
    )
    assert resolved == {"ra_microarcsec": 324_000_000_000, "dec_microarcsec": 36_000_000_000}
    with raises_code(ValidationError, "coordinate_required", 2):
        resolve_sky_position(SkyPosition())
    with raises_code(ValidationError, "ambiguous_coordinate", 2):
        resolve_sky_position(SkyPosition(ra_deg="90", ra_microarcsec=1, dec_deg="0"))
    with raises_code(ValidationError, "out_of_range", 2):
        resolve_sky_position(SkyPosition(ra_deg="360", dec_deg="0"))
    with raises_code(ValidationError, "out_of_range", 2):
        resolve_sky_position(SkyPosition(ra_deg="0", dec_deg="-90.000001"))
