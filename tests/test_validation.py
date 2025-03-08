import pytest

from astrovault.errors import AstrovaultError, ValidationError
from astrovault.validation_dates import (
    format_datetime,
    parse_date,
    parse_datetime,
)
from astrovault.validation_numbers import (
    estimated_cost_cents,
    format_money,
    parse_hours_to_minutes,
    parse_money_cents,
    require_float,
    require_int,
)
from astrovault.validation_text import (
    escape_like,
    optional_text,
    require_actor,
    require_choice,
    require_code,
    require_email,
    require_text,
)
from tests.conftest import raises_code


def test_actor_required() -> None:
    with raises_code(ValidationError, "actor_required", exit_code=2):
        require_actor("  ")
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
    with raises_code(ValidationError, "fractional_cents"):
        parse_money_cents("1.001")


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
    with raises_code(ValidationError, "fractional_minutes", exit_code=2):
        parse_hours_to_minutes("0.01")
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
    from astrovault.validation_numbers import (
        format_milli,
        parse_decimal_milli,
        parse_seconds_to_milliseconds,
    )

    assert parse_seconds_to_milliseconds("30") == 30_000
    assert parse_seconds_to_milliseconds("0.5") == 500
    assert parse_seconds_to_milliseconds(2) == 2000
    with raises_code(ValidationError, "fractional_milliseconds"):
        parse_seconds_to_milliseconds("0.0001")
    for bad in (0.5, True, None, "soon", "NaN"):
        with pytest.raises(ValidationError):
            parse_seconds_to_milliseconds(bad)  # type: ignore[arg-type]
    assert parse_decimal_milli("1.25", "seeing_arcsec") == 1250
    assert parse_decimal_milli("2", "airmass") == 2000
    with raises_code(ValidationError, "fractional_milli"):
        parse_decimal_milli("1.0001", "airmass")
    assert format_milli(30_000) == "30"
    assert format_milli(500) == "0.5"
    assert format_milli(1250) == "1.25"
    assert format_milli(1) == "0.001"
    assert format_milli(-1500) == "-1.5"
    assert format_milli(0) == "0"


def test_sha256_validation() -> None:
    from astrovault.validation_text import (
        is_sha256,
        require_sha256,
    )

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
    from astrovault.validation_numbers import (
        format_tenths,
        parse_decimal_tenths,
    )

    assert parse_decimal_tenths("12.5", "wind") == 125
    assert parse_decimal_tenths("-3", "temperature") == -30
    assert parse_decimal_tenths(7, "pressure") == 70
    assert format_tenths(125) == "12.5"
    assert format_tenths(-30) == "-3"
    assert format_tenths(5) == "0.5"
    assert format_tenths(-5) == "-0.5"
    assert format_tenths(0) == "0"
    with raises_code(ValidationError, "fractional_tenths"):
        parse_decimal_tenths("12.55", "wind")
    with pytest.raises(ValidationError):
        parse_decimal_tenths(1.5, "wind")  # type: ignore[arg-type]


def test_tax_cents_rounds_half_even() -> None:
    from astrovault.validation_numbers import (
        round_half_even_div,
        tax_cents,
    )

    assert tax_cents(10_000, 825) == 825  # 8.25% of $100.00 exactly
    assert tax_cents(0, 2000) == 0
    assert tax_cents(1050, 500) == 52  # 52.5 -> even 52
    assert tax_cents(1150, 500) == 58  # 57.5 -> even 58
    assert tax_cents(999, 1000) == 100  # 99.9 -> 100
    assert round_half_even_div(-1050 * 500, 10_000) == -52  # sign-symmetric


def test_resolve_exact_unit_spellings() -> None:
    from astrovault.validation_numbers import (
        parse_hours_to_minutes,
        resolve_exact_unit,
    )

    assert resolve_exact_unit("1.5", None, parse_hours_to_minutes, "hours") == 90
    assert resolve_exact_unit(None, 61, parse_hours_to_minutes, "hours") == 61
    assert resolve_exact_unit(None, None, parse_hours_to_minutes, "hours", default=0) == 0
    with raises_code(ValidationError, "ambiguous_quantity", 2):
        resolve_exact_unit("1", 60, parse_hours_to_minutes, "hours")
    with raises_code(ValidationError, "blank_field", 2):
        resolve_exact_unit(None, None, parse_hours_to_minutes, "hours")
    with raises_code(ValidationError, "invalid_integer", 2):
        resolve_exact_unit(None, True, parse_hours_to_minutes, "hours")  # type: ignore[arg-type]


def test_compact_error_helpers_carry_code_and_exit() -> None:
    from astrovault.errors import conflict, denied, refuse, unusable

    cases = [
        (refuse("bad_input", "nope"), "bad_input", 2),
        (conflict("already_there", "exists"), "already_there", 1),
        (denied("not_allowed", "denied"), "not_allowed", 1),
        (unusable("disk_gone", "unwritable"), "disk_gone", 2),
    ]
    for error, code, exit_code in cases:
        assert error.code == code
        assert error.exit_code == exit_code
        assert error.as_dict() == {"error": code, "message": error.message}


def test_require_codes_names_fields_once() -> None:
    from astrovault.validation_text import (
        optional_codes,
        require_codes,
    )

    assert require_codes(site_code="cerro-alto", telescope_code="tel-1") == (
        "cerro-alto",
        "tel-1",
    )
    assert require_codes(code="field-1") == ("field-1",)
    assert require_codes() == ()
    with raises_code(ValidationError, "invalid_code", 2) as caught:
        require_codes(site_code="cerro-alto", telescope_code="Tel 1")
    assert "telescope_code" in caught.value.message
    with raises_code(ValidationError, "invalid_code", 2) as caught:
        require_codes(site_code="BAD SITE", telescope_code="tel-1")
    assert "site_code" in caught.value.message
    assert optional_codes(instrument_code=None, config_code="cfg-1") == (None, "cfg-1")
    assert optional_codes(instrument_code="", config_code=None) == (None, None)
    assert optional_codes() == ()
    with raises_code(ValidationError, "invalid_code", 2) as caught:
        optional_codes(instrument_code="cam-1", config_code="CFG 1")
    assert "config_code" in caught.value.message


def test_require_id_bounds() -> None:
    from astrovault.validation_numbers import (
        MAX_ID,
        optional_id,
        require_id,
    )

    assert require_id(1, "allocation_id") == 1
    assert require_id(MAX_ID, "allocation_id") == MAX_ID
    assert optional_id(None, "allocation_id") is None
    assert optional_id(42, "exposure_id") == 42
    for bad in (0, -1, MAX_ID + 1):
        with raises_code(ValidationError, "out_of_range", 2) as caught:
            require_id(bad, "visit_id")
        assert "visit_id" in caught.value.message
    for bad in (True, None, "7", 1.5):
        with raises_code(ValidationError, "invalid_integer", 2):
            require_id(bad, "frame_id")  # type: ignore[arg-type]
    with raises_code(ValidationError, "out_of_range", 2):
        optional_id(0, "allocation_id")


def test_actor_pair_helpers() -> None:
    from astrovault.validation_numbers import require_actor_id
    from astrovault.validation_text import (
        require_actor_code,
        require_actor_codes,
    )

    assert require_actor_code(" ops ", "grant-1") == ("ops", "grant-1")
    assert require_actor_code("ops", "grant-1", "grant_code") == ("ops", "grant-1")
    with raises_code(ValidationError, "invalid_code", 2) as caught:
        require_actor_code("ops", "BAD CODE", "grant_code")
    assert "grant_code" in caught.value.message
    with raises_code(ValidationError, "actor_required", 2):
        require_actor_code("", "grant-1")
    assert require_actor_codes("ops", site_code="cerro-alto", telescope_code="tel-1") == (
        "ops",
        "cerro-alto",
        "tel-1",
    )
    with raises_code(ValidationError, "invalid_code", 2) as caught:
        require_actor_codes("ops", site_code="cerro-alto", telescope_code="Tel 1")
    assert "telescope_code" in caught.value.message
    assert require_actor_id("ops", 7, "allocation_id") == ("ops", 7)
    with raises_code(ValidationError, "out_of_range", 2) as caught:
        require_actor_id("ops", 0, "allocation_id")
    assert "allocation_id" in caught.value.message
    with raises_code(ValidationError, "actor_required", 2):
        require_actor_id("  ", 7, "allocation_id")


def test_decimal_micro_exactness() -> None:
    from astrovault.validation_numbers import (
        format_micro,
        parse_decimal_micro,
    )

    assert parse_decimal_micro("0.001", "ra_deg") == 1000
    assert parse_decimal_micro("12.5", "dec_deg") == 12_500_000
    assert parse_decimal_micro("-0.25", "coefficient") == -250_000
    assert parse_decimal_micro(3, "dark_current") == 3_000_000
    with raises_code(ValidationError, "fractional_micro", 2):
        parse_decimal_micro("0.0000001", "ra_deg")
    with raises_code(ValidationError, "invalid_decimal", 2):
        parse_decimal_micro(1.5, "ra_deg")  # type: ignore[arg-type]
    assert format_micro(1500) == "0.0015"
    assert format_micro(12_500_000) == "12.5"
    assert format_micro(-250_000) == "-0.25"
    assert format_micro(1) == "0.000001"
    assert format_micro(0) == "0"
    assert format_micro(-3_000_000) == "-3"


def test_date_window_and_segregation_helpers() -> None:
    from astrovault.errors import PermissionDeniedError
    from astrovault.validation_dates import parse_date_window
    from astrovault.validation_text import require_segregated

    starts, ends = parse_date_window("2027-01-01", "2027-12-31")
    assert starts.isoformat() == "2027-01-01"
    assert ends.isoformat() == "2027-12-31"
    same_day = parse_date_window("2027-06-15", "2027-06-15")
    assert same_day[0] == same_day[1]
    with raises_code(ValidationError, "invalid_date_range", 2):
        parse_date_window("2027-12-31", "2027-01-01")
    require_segregated("approver", "recorder", "expenditure_segregation", "approve")
    with raises_code(PermissionDeniedError, "expenditure_segregation"):
        require_segregated("recorder", "recorder", "expenditure_segregation", "approve")
    with raises_code(PermissionDeniedError, "inkind_segregation") as caught:
        require_segregated("recorder", "recorder", "inkind_segregation", "verify")
    assert "verify" in caught.value.message


def test_derive_effective_status_and_as_of() -> None:
    from datetime import date

    from astrovault.validation_dates import (
        derive_effective_status,
        parse_as_of_date,
    )

    row = {"code": "ms-1", "status": "pending", "due_on": "2027-03-31"}
    shape = {
        "flag": "is_overdue",
        "derived_status": "overdue",
        "date_field": "due_on",
        "open_statuses": ("pending", "submitted"),
    }
    late = derive_effective_status(dict(row), as_of=date(2027, 7, 1), **shape)  # type: ignore[arg-type]
    assert late["is_overdue"] is True and late["effective_status"] == "overdue"
    assert late["status"] == "pending"
    early = derive_effective_status(dict(row), as_of=date(2027, 3, 31), **shape)  # type: ignore[arg-type]
    assert early["is_overdue"] is False and early["effective_status"] == "pending"
    accepted = derive_effective_status(
        {**row, "status": "accepted"},
        as_of=date(2027, 7, 1),
        **shape,  # type: ignore[arg-type]
    )
    assert accepted["is_overdue"] is False
    assert accepted["effective_status"] == "accepted"
    assert parse_as_of_date("2027-07-01") == date(2027, 7, 1)
    with raises_code(ValidationError, "invalid_date", 2):
        parse_as_of_date("01/07/2027")


def test_doi_classifier_version_and_share_bps() -> None:
    from astrovault.validation_numbers import share_bps
    from astrovault.validation_text import (
        optional_doi,
        require_classifier_id,
        require_version_label,
    )

    assert optional_doi(None) is None and optional_doi("") is None
    assert optional_doi("10.5281/zenodo.1234567") == "10.5281/zenodo.1234567"
    assert optional_doi("10.123456789/a-b_c.d;e") == "10.123456789/a-b_c.d;e"
    for bad_doi in ("10.123/short-registrant", "11.12345/wrong-prefix", "10.12345/"):
        with raises_code(ValidationError, "invalid_doi", 2):
            optional_doi(bad_doi)
    assert require_classifier_id("volunteer.42_x") == "volunteer.42_x"
    for bad_id in ("V", "has space", "a@b.org", "-leading", "_leading"):
        with raises_code(ValidationError, "invalid_classifier_id", 2):
            require_classifier_id(bad_id)
    assert require_version_label("2026.1-rc2") == "2026.1-rc2"
    with raises_code(ValidationError, "invalid_version_label", 2):
        require_version_label("DR 1 (final)")
    # Floored shares never round up into a threshold.
    assert share_bps(2, 3) == 6666 and share_bps(1, 3) == 3333
    assert share_bps(3, 4) == 7500 and share_bps(0, 0) == 0
    assert share_bps(5, 0) == 0 and share_bps(10_001, 10_000) == 10_001
