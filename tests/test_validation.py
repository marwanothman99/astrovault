import pytest

from astrovault.errors import AstrovaultError, ValidationError
from astrovault.validation import (
    escape_like,
    format_money,
    parse_date,
    parse_datetime,
    parse_money_cents,
    require_actor,
    require_code,
    require_email,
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
    from astrovault.validation import (
        format_datetime,
        optional_text,
        parse_datetime,
        require_choice,
        require_float,
        require_int,
        require_text,
    )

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
