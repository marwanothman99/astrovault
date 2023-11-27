import pytest

from astrovault.errors import AstrovaultError, ValidationError
from astrovault.validation import (
    escape_like,
    estimated_cost_cents,
    format_datetime,
    format_money,
    optional_text,
    parse_date,
    parse_datetime,
    parse_hours_to_minutes,
    parse_money_cents,
    require_actor,
    require_choice,
    require_code,
    require_email,
    require_float,
    require_int,
    require_text,
)


def test_actor_required() -> None:
    with pytest.raises(ValidationError) as caught:
        require_actor("  ")
    assert caught.value.code == "actor_required"
    assert caught.value.exit_code == 2
    assert require_actor(" ops ") == "ops"


def test_code_rules() -> None:
    assert require_code("site-01") == "site-01"
    for bad in ("A", "a", "-x", "has space", ""):
        with pytest.raises(ValidationError):
            require_code(bad)


def test_email_rules() -> None:
    assert require_email("pi@example.org") == "pi@example.org"
    with pytest.raises(ValidationError):
        require_email("not-an-email")


def test_money_exact_cents() -> None:
    assert parse_money_cents("12.34") == 1234
    assert parse_money_cents("-0.05") == -5
    assert format_money(1234) == "12.34"
    assert format_money(-5) == "-0.05"
    with pytest.raises(ValidationError) as caught:
        parse_money_cents("1.001")
    assert caught.value.code == "fractional_cents"


def test_dates_and_datetimes() -> None:
    assert parse_date("2026-12-22").isoformat() == "2026-12-22"
    assert parse_datetime("2026-12-22T10:00:00Z").hour == 10
    assert parse_datetime("2026-12-22T12:00:00+02:00").hour == 10
    with pytest.raises(ValidationError):
        parse_date("22/12/2026")


def test_escape_like_and_error_dict() -> None:
    assert escape_like("a%b_c\\d") == "a\\%b\\_c\\\\d"
    assert AstrovaultError("boom", code="x").as_dict() == {"error": "x", "message": "boom"}


def test_more_validation_branches() -> None:
    assert optional_text(None, "notes") == ""
    assert require_text(" x ", "name") == "x"
    with pytest.raises(ValidationError):
        require_text("x" * 10, "name", max_length=3)
    with pytest.raises(ValidationError):
        optional_text("x" * 10, "notes", max_length=3)
    assert require_choice("a", ("a", "b"), "kind") == "a"
    with pytest.raises(ValidationError):
        require_choice("c", ("a", "b"), "kind")
    assert require_int(3, "n", minimum=1, maximum=5) == 3
    for bad in (0, 6, True, None):
        with pytest.raises(ValidationError):
            require_int(bad, "n", minimum=1, maximum=5)  # type: ignore[arg-type]
    assert require_float(2, "x", minimum=0.0, maximum=3.0) == 2.0
    for bad in (-1.0, 4.0, float("nan"), float("inf"), "1", None):
        with pytest.raises(ValidationError):
            require_float(bad, "x", minimum=0.0, maximum=3.0)  # type: ignore[arg-type]
    stamp = parse_datetime("2026-12-22 10:00:00")
    assert format_datetime(stamp) == "2026-12-22T10:00:00Z"
    with pytest.raises(ValidationError):
        parse_datetime("not a datetime")
    with pytest.raises(ValidationError):
        parse_money_cents("lots")
    with pytest.raises(ValidationError):
        parse_money_cents("NaN")


def test_hours_parse_exactly_to_minutes() -> None:
    assert parse_hours_to_minutes("1.5") == 90
    assert parse_hours_to_minutes("0.1") == 6  # exact via Decimal, not float
    assert parse_hours_to_minutes(2) == 120
    assert parse_hours_to_minutes("40") == 2400
    with pytest.raises(ValidationError) as caught:  # 0.01h is 0.6 minutes
        parse_hours_to_minutes("0.01")
    assert caught.value.code == "fractional_minutes"
    assert caught.value.exit_code == 2
    for bad in (1.5, True, None, "lots", "NaN", "inf"):
        with pytest.raises(ValidationError):
            parse_hours_to_minutes(bad)  # type: ignore[arg-type]


def test_estimated_cost_rounds_half_even() -> None:
    assert estimated_cost_cents(60, 12000) == 12000
    assert estimated_cost_cents(90, 12000) == 18000
    assert estimated_cost_cents(30, 101) == 50  # 50.5 -> even 50
    assert estimated_cost_cents(90, 101) == 152  # 151.5 -> even 152
    assert estimated_cost_cents(1, 100) == 2  # 1.666... -> 2
    assert estimated_cost_cents(45, 0) == 0  # not charged


def test_seconds_and_milli_parse_exactly() -> None:
    from astrovault.validation import format_milli, parse_decimal_milli, parse_seconds_to_milliseconds

    assert parse_seconds_to_milliseconds("30") == 30_000
    assert parse_seconds_to_milliseconds("0.5") == 500
    assert parse_seconds_to_milliseconds(2) == 2000
    with pytest.raises(ValidationError) as caught:
        parse_seconds_to_milliseconds("0.0001")
    assert caught.value.code == "fractional_milliseconds"
    for bad in (0.5, True, None, "soon", "NaN"):
        with pytest.raises(ValidationError):
            parse_seconds_to_milliseconds(bad)  # type: ignore[arg-type]
    assert parse_decimal_milli("1.25", "seeing_arcsec") == 1250
    assert parse_decimal_milli("2", "airmass") == 2000
    with pytest.raises(ValidationError) as caught:
        parse_decimal_milli("1.0001", "airmass")
    assert caught.value.code == "fractional_milli"
    assert format_milli(30_000) == "30"
    assert format_milli(500) == "0.5"
    assert format_milli(1250) == "1.25"
    assert format_milli(1) == "0.001"
    assert format_milli(-1500) == "-1.5"
    assert format_milli(0) == "0"


def test_sha256_validation() -> None:
    from astrovault.validation import is_sha256, require_sha256

    digest = "a" * 64
    assert require_sha256(digest.upper()) == digest  # normalised to lowercase
    assert is_sha256(digest)
    assert not is_sha256(digest.upper())
    assert not is_sha256("xyz")
    assert not is_sha256(None)
    for bad in ("a" * 63, "g" * 64, "", None):
        with pytest.raises(ValidationError) as caught:
            require_sha256(bad)  # type: ignore[arg-type]
        assert caught.value.code in ("invalid_checksum", "blank_field")


def test_decimal_tenths_exact() -> None:
    from astrovault.validation import format_tenths, parse_decimal_tenths

    assert parse_decimal_tenths("12.5", "wind") == 125
    assert parse_decimal_tenths("-3", "temperature") == -30
    assert parse_decimal_tenths(7, "pressure") == 70
    assert format_tenths(125) == "12.5"
    assert format_tenths(-30) == "-3"
    assert format_tenths(5) == "0.5"
    assert format_tenths(-5) == "-0.5"
    assert format_tenths(0) == "0"
    with pytest.raises(ValidationError) as caught:
        parse_decimal_tenths("12.55", "wind")
    assert caught.value.code == "fractional_tenths"
    with pytest.raises(ValidationError):
        parse_decimal_tenths(1.5, "wind")  # type: ignore[arg-type]


def test_tax_cents_rounds_half_even() -> None:
    from astrovault.validation import round_half_even_div, tax_cents

    assert tax_cents(10_000, 825) == 825  # 8.25% of $100.00 exactly
    assert tax_cents(0, 2000) == 0
    assert tax_cents(1050, 500) == 52  # 52.5 -> even 52
    assert tax_cents(1150, 500) == 58  # 57.5 -> even 58
    assert tax_cents(999, 1000) == 100  # 99.9 -> 100
    assert round_half_even_div(-1050 * 500, 10_000) == -52  # sign-symmetric
