import pytest

from astrovault import validation_dates as vd
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault.errors import AstrovaultError, ValidationError
from tests.conftest import raises_code


def test_actor_required() -> None:
    with raises_code(ValidationError, "actor_required", exit_code=2):
        vt.require_actor("  ")
    assert vt.require_actor(" ops ") == "ops"


def test_code_rules() -> None:
    assert vt.require_code("site-01") == "site-01"
    for bad in ("A", "a", "-x", "has space", ""):
        with pytest.raises(ValidationError):
            vt.require_code(bad)


def test_email_rules() -> None:
    assert vt.require_email("pi@example.org") == "pi@example.org"
    with pytest.raises(ValidationError):
        vt.require_email("not-an-email")


def test_money_exact_cents() -> None:
    assert vn.parse_money_cents("12.34") == 1234
    assert vn.parse_money_cents("-0.05") == -5
    assert vn.format_money(1234) == "12.34"
    assert vn.format_money(-5) == "-0.05"
    with raises_code(ValidationError, "fractional_cents"):
        vn.parse_money_cents("1.001")


def test_dates_and_datetimes() -> None:
    assert vd.parse_date("2026-12-22").isoformat() == "2026-12-22"
    assert vd.parse_datetime("2026-12-22T10:00:00Z").hour == 10
    assert vd.parse_datetime("2026-12-22T12:00:00+02:00").hour == 10
    with pytest.raises(ValidationError):
        vd.parse_date("22/12/2026")


def test_escape_like_and_error_dict() -> None:
    assert vt.escape_like("a%b_c\\d") == "a\\%b\\_c\\\\d"
    assert AstrovaultError("boom", code="x").as_dict() == {"error": "x", "message": "boom"}


def test_more_validation_branches() -> None:
    assert vt.optional_text(None, "notes") == ""
    assert vt.require_text(" x ", "name") == "x"
    with pytest.raises(ValidationError):
        vt.require_text("x" * 10, "name", max_length=3)
    with pytest.raises(ValidationError):
        vt.optional_text("x" * 10, "notes", max_length=3)
    assert vt.require_choice("a", ("a", "b"), "kind") == "a"
    with pytest.raises(ValidationError):
        vt.require_choice("c", ("a", "b"), "kind")
    assert vn.require_int(3, "n", minimum=1, maximum=5) == 3
    for bad in (0, 6, True, None):
        with pytest.raises(ValidationError):
            vn.require_int(bad, "n", minimum=1, maximum=5)  # type: ignore[arg-type]
    assert vn.require_float(2, "x", minimum=0.0, maximum=3.0) == 2.0
    for bad in (-1.0, 4.0, float("nan"), float("inf"), "1", None):
        with pytest.raises(ValidationError):
            vn.require_float(bad, "x", minimum=0.0, maximum=3.0)  # type: ignore[arg-type]
    stamp = vd.parse_datetime("2026-12-22 10:00:00")
    assert vd.format_datetime(stamp) == "2026-12-22T10:00:00Z"
    with pytest.raises(ValidationError):
        vd.parse_datetime("not a datetime")
    with pytest.raises(ValidationError):
        vn.parse_money_cents("lots")
    with pytest.raises(ValidationError):
        vn.parse_money_cents("NaN")


def test_hours_parse_exactly_to_minutes() -> None:
    assert vn.parse_hours_to_minutes("1.5") == 90
    assert vn.parse_hours_to_minutes("0.1") == 6  # exact via Decimal, not float
    assert vn.parse_hours_to_minutes(2) == 120
    assert vn.parse_hours_to_minutes("40") == 2400
    with raises_code(ValidationError, "fractional_minutes", exit_code=2):
        vn.parse_hours_to_minutes("0.01")
    for bad in (1.5, True, None, "lots", "NaN", "inf"):
        with pytest.raises(ValidationError):
            vn.parse_hours_to_minutes(bad)  # type: ignore[arg-type]


def test_estimated_cost_rounds_half_even() -> None:
    assert vn.estimated_cost_cents(60, 12000) == 12000
    assert vn.estimated_cost_cents(90, 12000) == 18000
    assert vn.estimated_cost_cents(30, 101) == 50  # 50.5 -> even 50
    assert vn.estimated_cost_cents(90, 101) == 152  # 151.5 -> even 152
    assert vn.estimated_cost_cents(1, 100) == 2  # 1.666... -> 2
    assert vn.estimated_cost_cents(45, 0) == 0  # not charged


def test_seconds_and_milli_parse_exactly() -> None:
    assert vn.parse_seconds_to_milliseconds("30") == 30_000
    assert vn.parse_seconds_to_milliseconds("0.5") == 500
    assert vn.parse_seconds_to_milliseconds(2) == 2000
    with raises_code(ValidationError, "fractional_milliseconds"):
        vn.parse_seconds_to_milliseconds("0.0001")
    for bad in (0.5, True, None, "soon", "NaN"):
        with pytest.raises(ValidationError):
            vn.parse_seconds_to_milliseconds(bad)  # type: ignore[arg-type]
    assert vn.parse_decimal_milli("1.25", "seeing_arcsec") == 1250
    assert vn.parse_decimal_milli("2", "airmass") == 2000
    with raises_code(ValidationError, "fractional_milli"):
        vn.parse_decimal_milli("1.0001", "airmass")
    assert vn.format_milli(30_000) == "30"
    assert vn.format_milli(500) == "0.5"
    assert vn.format_milli(1250) == "1.25"
    assert vn.format_milli(1) == "0.001"
    assert vn.format_milli(-1500) == "-1.5"
    assert vn.format_milli(0) == "0"


def test_sha256_validation() -> None:
    digest = "a" * 64
    assert vt.require_sha256(digest.upper()) == digest  # normalised to lowercase
    assert vt.is_sha256(digest)
    assert not vt.is_sha256(digest.upper())
    assert not vt.is_sha256("xyz")
    assert not vt.is_sha256(None)
    for bad in ("a" * 63, "g" * 64, "", None):
        with pytest.raises(ValidationError) as caught:
            vt.require_sha256(bad)  # type: ignore[arg-type]
        assert caught.value.code in ("invalid_checksum", "blank_field")


def test_decimal_tenths_exact() -> None:
    assert vn.parse_decimal_tenths("12.5", "wind") == 125
    assert vn.parse_decimal_tenths("-3", "temperature") == -30
    assert vn.parse_decimal_tenths(7, "pressure") == 70
    assert vn.format_tenths(125) == "12.5"
    assert vn.format_tenths(-30) == "-3"
    assert vn.format_tenths(5) == "0.5"
    assert vn.format_tenths(-5) == "-0.5"
    assert vn.format_tenths(0) == "0"
    with raises_code(ValidationError, "fractional_tenths"):
        vn.parse_decimal_tenths("12.55", "wind")
    with pytest.raises(ValidationError):
        vn.parse_decimal_tenths(1.5, "wind")  # type: ignore[arg-type]


def test_tax_cents_rounds_half_even() -> None:
    assert vn.tax_cents(10_000, 825) == 825  # 8.25% of $100.00 exactly
    assert vn.tax_cents(0, 2000) == 0
    assert vn.tax_cents(1050, 500) == 52  # 52.5 -> even 52
    assert vn.tax_cents(1150, 500) == 58  # 57.5 -> even 58
    assert vn.tax_cents(999, 1000) == 100  # 99.9 -> 100
    assert vn.round_half_even_div(-1050 * 500, 10_000) == -52  # sign-symmetric


def test_resolve_exact_unit_spellings() -> None:
    assert vn.resolve_exact_unit("1.5", None, vn.parse_hours_to_minutes, "hours") == 90
    assert vn.resolve_exact_unit(None, 61, vn.parse_hours_to_minutes, "hours") == 61
    assert vn.resolve_exact_unit(None, None, vn.parse_hours_to_minutes, "hours", default=0) == 0
    with raises_code(ValidationError, "ambiguous_quantity", 2):
        vn.resolve_exact_unit("1", 60, vn.parse_hours_to_minutes, "hours")
    with raises_code(ValidationError, "blank_field", 2):
        vn.resolve_exact_unit(None, None, vn.parse_hours_to_minutes, "hours")
    with raises_code(ValidationError, "invalid_integer", 2):
        vn.resolve_exact_unit(None, True, vn.parse_hours_to_minutes, "hours")  # type: ignore[arg-type]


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
    assert vt.require_codes(site_code="cerro-alto", telescope_code="tel-1") == (
        "cerro-alto",
        "tel-1",
    )
    assert vt.require_codes(code="field-1") == ("field-1",)
    assert vt.require_codes() == ()
    with raises_code(ValidationError, "invalid_code", 2) as caught:
        vt.require_codes(site_code="cerro-alto", telescope_code="Tel 1")
    assert "telescope_code" in caught.value.message
    with raises_code(ValidationError, "invalid_code", 2) as caught:
        vt.require_codes(site_code="BAD SITE", telescope_code="tel-1")
    assert "site_code" in caught.value.message
    assert vt.optional_codes(instrument_code=None, config_code="cfg-1") == (None, "cfg-1")
    assert vt.optional_codes(instrument_code="", config_code=None) == (None, None)
    assert vt.optional_codes() == ()
    with raises_code(ValidationError, "invalid_code", 2) as caught:
        vt.optional_codes(instrument_code="cam-1", config_code="CFG 1")
    assert "config_code" in caught.value.message


def test_require_id_bounds() -> None:
    assert vn.require_id(1, "allocation_id") == 1
    assert vn.require_id(vn.MAX_ID, "allocation_id") == vn.MAX_ID
    assert vn.optional_id(None, "allocation_id") is None
    assert vn.optional_id(42, "exposure_id") == 42
    for bad in (0, -1, vn.MAX_ID + 1):
        with raises_code(ValidationError, "out_of_range", 2) as caught:
            vn.require_id(bad, "visit_id")
        assert "visit_id" in caught.value.message
    for bad in (True, None, "7", 1.5):
        with raises_code(ValidationError, "invalid_integer", 2):
            vn.require_id(bad, "frame_id")  # type: ignore[arg-type]
    with raises_code(ValidationError, "out_of_range", 2):
        vn.optional_id(0, "allocation_id")


def test_actor_pair_helpers() -> None:
    assert vt.require_actor_code(" ops ", "grant-1") == ("ops", "grant-1")
    assert vt.require_actor_code("ops", "grant-1", "grant_code") == ("ops", "grant-1")
    with raises_code(ValidationError, "invalid_code", 2) as caught:
        vt.require_actor_code("ops", "BAD CODE", "grant_code")
    assert "grant_code" in caught.value.message
    with raises_code(ValidationError, "actor_required", 2):
        vt.require_actor_code("", "grant-1")
    assert vt.require_actor_codes("ops", site_code="cerro-alto", telescope_code="tel-1") == (
        "ops",
        "cerro-alto",
        "tel-1",
    )
    with raises_code(ValidationError, "invalid_code", 2) as caught:
        vt.require_actor_codes("ops", site_code="cerro-alto", telescope_code="Tel 1")
    assert "telescope_code" in caught.value.message
    assert vn.require_actor_id("ops", 7, "allocation_id") == ("ops", 7)
    with raises_code(ValidationError, "out_of_range", 2) as caught:
        vn.require_actor_id("ops", 0, "allocation_id")
    assert "allocation_id" in caught.value.message
    with raises_code(ValidationError, "actor_required", 2):
        vn.require_actor_id("  ", 7, "allocation_id")


def test_decimal_micro_exactness() -> None:
    assert vn.parse_decimal_micro("0.001", "ra_deg") == 1000
    assert vn.parse_decimal_micro("12.5", "dec_deg") == 12_500_000
    assert vn.parse_decimal_micro("-0.25", "coefficient") == -250_000
    assert vn.parse_decimal_micro(3, "dark_current") == 3_000_000
    with raises_code(ValidationError, "fractional_micro", 2):
        vn.parse_decimal_micro("0.0000001", "ra_deg")
    with raises_code(ValidationError, "invalid_decimal", 2):
        vn.parse_decimal_micro(1.5, "ra_deg")  # type: ignore[arg-type]
    assert vn.format_micro(1500) == "0.0015"
    assert vn.format_micro(12_500_000) == "12.5"
    assert vn.format_micro(-250_000) == "-0.25"
    assert vn.format_micro(1) == "0.000001"
    assert vn.format_micro(0) == "0"
    assert vn.format_micro(-3_000_000) == "-3"


def test_date_window_and_segregation_helpers() -> None:
    from astrovault.errors import PermissionDeniedError

    starts, ends = vd.parse_date_window("2027-01-01", "2027-12-31")
    assert starts.isoformat() == "2027-01-01"
    assert ends.isoformat() == "2027-12-31"
    same_day = vd.parse_date_window("2027-06-15", "2027-06-15")
    assert same_day[0] == same_day[1]
    with raises_code(ValidationError, "invalid_date_range", 2):
        vd.parse_date_window("2027-12-31", "2027-01-01")
    vt.require_segregated("approver", "recorder", "expenditure_segregation", "approve")
    with raises_code(PermissionDeniedError, "expenditure_segregation"):
        vt.require_segregated("recorder", "recorder", "expenditure_segregation", "approve")
    with raises_code(PermissionDeniedError, "inkind_segregation") as caught:
        vt.require_segregated("recorder", "recorder", "inkind_segregation", "verify")
    assert "verify" in caught.value.message


def test_derive_effective_status_and_as_of() -> None:
    from datetime import date

    row = {"code": "ms-1", "status": "pending", "due_on": "2027-03-31"}
    shape = {
        "flag": "is_overdue",
        "derived_status": "overdue",
        "date_field": "due_on",
        "open_statuses": ("pending", "submitted"),
    }
    late = vd.derive_effective_status(dict(row), as_of=date(2027, 7, 1), **shape)  # type: ignore[arg-type]
    assert late["is_overdue"] is True and late["effective_status"] == "overdue"
    assert late["status"] == "pending"
    early = vd.derive_effective_status(dict(row), as_of=date(2027, 3, 31), **shape)  # type: ignore[arg-type]
    assert early["is_overdue"] is False and early["effective_status"] == "pending"
    accepted = vd.derive_effective_status(
        {**row, "status": "accepted"},
        as_of=date(2027, 7, 1),
        **shape,  # type: ignore[arg-type]
    )
    assert accepted["is_overdue"] is False
    assert accepted["effective_status"] == "accepted"
    assert vd.parse_as_of_date("2027-07-01") == date(2027, 7, 1)
    with raises_code(ValidationError, "invalid_date", 2):
        vd.parse_as_of_date("01/07/2027")


def test_doi_classifier_version_and_share_bps() -> None:
    assert vt.optional_doi(None) is None and vt.optional_doi("") is None
    assert vt.optional_doi("10.5281/zenodo.1234567") == "10.5281/zenodo.1234567"
    assert vt.optional_doi("10.123456789/a-b_c.d;e") == "10.123456789/a-b_c.d;e"
    for bad_doi in ("10.123/short-registrant", "11.12345/wrong-prefix", "10.12345/"):
        with raises_code(ValidationError, "invalid_doi", 2):
            vt.optional_doi(bad_doi)
    assert vt.require_classifier_id("volunteer.42_x") == "volunteer.42_x"
    for bad_id in ("V", "has space", "a@b.org", "-leading", "_leading"):
        with raises_code(ValidationError, "invalid_classifier_id", 2):
            vt.require_classifier_id(bad_id)
    assert vt.require_version_label("2026.1-rc2") == "2026.1-rc2"
    with raises_code(ValidationError, "invalid_version_label", 2):
        vt.require_version_label("DR 1 (final)")
    # Floored shares never round up into a threshold.
    assert vn.share_bps(2, 3) == 6666 and vn.share_bps(1, 3) == 3333
    assert vn.share_bps(3, 4) == 7500 and vn.share_bps(0, 0) == 0
    assert vn.share_bps(5, 0) == 0 and vn.share_bps(10_001, 10_000) == 10_001


def test_whole_calendar_months_reversed_span() -> None:
    from datetime import date

    assert vd.whole_calendar_months(date(2027, 1, 31), date(2027, 2, 28)) == 1
    assert vd.whole_calendar_months(date(2027, 2, 28), date(2027, 1, 31)) == -1
    assert vd.whole_calendar_months(date(2027, 2, 27), date(2027, 1, 31)) == 0
