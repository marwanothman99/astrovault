"""Staff members and certifications: limits, expiry boundaries, guards."""

from datetime import date

import pytest

from astrovault import staff
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.registry_common import Page
from astrovault.store import Store
from tests.conftest import ACTOR, call_with, make_site, make_staff, raises_code

CERT = {
    "actor": ACTOR,
    "staff_code": "op-1",
    "certification": "dome-operations",
    "issued_on": "2027-01-01",
    "expires_on": "2027-12-31",
}


def certify(store: Store, **overrides: object) -> dict:
    return call_with(store, staff.add_certification, CERT, overrides)


def test_create_defaults_and_home_site(store: Store) -> None:
    make_site(store)
    member = make_staff(store, home_site_code="cerro-alto")
    assert member["status"] == "active" and member["staff_role"] == "operator"
    assert member["max_shift_minutes"] == 720 and member["min_rest_minutes"] == 480
    assert staff.get_staff_member(store, "op-1")["home_site_code"] == "cerro-alto"
    rows, total = staff.list_staff_members(
        store, staff_role="operator", home_site_code="cerro-alto", page=Page(search="Olive")
    )
    assert total == 1 and rows[0]["code"] == "op-1"
    rows, total = staff.list_staff_members(store, staff_role="manager")
    assert (rows, total) == ([], 0)


@pytest.mark.parametrize(
    "overrides,code",
    [
        ({"staff_role": "captain"}, "invalid_choice"),
        ({"email": "not-an-email"}, "invalid_email"),
        ({"max_shift_minutes": 29}, "out_of_range"),
        ({"max_shift_minutes": 1441}, "out_of_range"),
        ({"min_rest_minutes": -1}, "out_of_range"),
        ({"min_rest_minutes": 2881}, "out_of_range"),
        ({"full_name": "  "}, "blank_field"),
    ],
)
def test_create_validation(store: Store, overrides: dict, code: str) -> None:
    with raises_code(ValidationError, code, 2):
        make_staff(store, **overrides)


def test_create_limit_boundaries_accepted(store: Store) -> None:
    member = make_staff(store, max_shift_minutes=30, min_rest_minutes=0)
    assert member["max_shift_minutes"] == 30 and member["min_rest_minutes"] == 0
    other = make_staff(
        store, "op-2", email="op-2@example.org", max_shift_minutes=1440, min_rest_minutes=2880
    )
    assert other["max_shift_minutes"] == 1440 and other["min_rest_minutes"] == 2880


def test_duplicate_code_and_email_conflict(store: Store) -> None:
    make_staff(store)
    with raises_code(ConflictError, "staff_member_exists", 1):
        make_staff(store, email="other@example.org")
    with raises_code(ConflictError, "email_taken", 1) as caught:
        make_staff(store, "op-2")
    assert "op-1" in str(caught.value)


def test_home_site_must_exist_and_be_live(store: Store) -> None:
    with raises_code(NotFoundError, "site_not_found", 1):
        make_staff(store, home_site_code="nowhere")
    make_site(store)
    from astrovault import sites

    sites.set_site_status(store, actor=ACTOR, code="cerro-alto", status="decommissioned")
    with raises_code(ConflictError, "home_site_decommissioned", 1):
        make_staff(store, home_site_code="cerro-alto")


def test_status_lifecycle(store: Store) -> None:
    make_staff(store)
    assert staff.set_staff_status(store, actor=ACTOR, code="op-1", status="on-leave")["status"] == (
        "on-leave"
    )
    with raises_code(ConflictError, "staff_not_active", 1):
        staff.require_active_staff(store, "op-1")
    staff.set_staff_status(store, actor=ACTOR, code="op-1", status="active")
    assert staff.require_active_staff(store, "op-1")["code"] == "op-1"
    staff.set_staff_status(store, actor=ACTOR, code="op-1", status="departed")
    with raises_code(StateError, "invalid_transition", 1):
        staff.set_staff_status(store, actor=ACTOR, code="op-1", status="active")
    with raises_code(NotFoundError, "staff_member_not_found", 1):
        staff.get_staff_member(store, "ghost-1")


def test_certification_derived_status_boundaries(store: Store) -> None:
    make_staff(store)
    row = certify(store)
    assert row["certification"] == "dome-operations"
    cases = [
        ("2026-12-31", "not-yet-valid", 365),
        ("2027-01-01", "valid", 364),
        ("2027-12-31", "valid", 0),
        ("2028-01-01", "expired", -1),
    ]
    for as_of, expected, days in cases:
        rows, total = staff.list_certifications(store, "op-1", as_of=as_of)
        assert total == 1
        assert rows[0]["certification_status"] == expected, as_of
        assert rows[0]["days_until_expiry"] == days, as_of
    assert staff.certification_status(row, date(2027, 6, 1)) == "valid"


def test_certification_validation_and_duplicates(store: Store) -> None:
    make_staff(store)
    with raises_code(ValidationError, "certification_window_invalid", 2):
        certify(store, expires_on="2027-01-01")
    with raises_code(ValidationError, "invalid_choice", 2):
        certify(store, certification="rocketry")
    with raises_code(NotFoundError, "staff_member_not_found", 1):
        certify(store, staff_code="ghost-1")
    certify(store)
    with raises_code(ConflictError, "certification_exists", 1):
        certify(store, expires_on="2028-06-30")
    renewal = certify(store, issued_on="2028-01-01", expires_on="2028-12-31")
    assert renewal["issued_on"] == "2028-01-01"
    _rows, total = staff.list_certifications(store, "op-1")
    assert total == 2
    staff.set_staff_status(store, actor=ACTOR, code="op-1", status="departed")
    with raises_code(ConflictError, "staff_not_active", 1):
        certify(store, certification="first-aid")


def test_require_certification_outcomes(store: Store) -> None:
    make_staff(store)
    with raises_code(ConflictError, "certification_missing", 1):
        staff.require_certification(store, "op-1", "laser-safety", (date(2027, 6, 1),))
    certify(store)
    staff.require_certification(store, "op-1", "dome-operations", (date(2027, 12, 31),))
    with raises_code(ConflictError, "certification_expired", 1) as caught:
        staff.require_certification(store, "op-1", "dome-operations", (date(2028, 1, 1),))
    assert "2027-12-31" in str(caught.value)
    with raises_code(ConflictError, "certification_not_yet_valid", 1):
        staff.require_certification(store, "op-1", "dome-operations", (date(2026, 12, 31),))
    # A window straddling expiry is covered by no single certificate.
    with raises_code(ConflictError, "certification_expired", 1):
        staff.require_certification(
            store, "op-1", "dome-operations", (date(2027, 12, 31), date(2028, 1, 1))
        )


def test_staff_mutations_are_audited(store: Store) -> None:
    make_staff(store)
    certify(store)
    actions = [row["action"] for row in store.query("SELECT action FROM audit_log ORDER BY id")]
    assert actions == ["staff_member.create", "staff_certification.create"]
    with raises_code(ValidationError, "actor_required", 2):
        staff.create_staff_member(
            store,
            actor="",
            code="op-9",
            full_name="No Actor",
            email="op-9@example.org",
            staff_role="operator",
        )


def test_list_filter_guards(store: Store) -> None:
    make_staff(store)
    with raises_code(ValidationError, "unknown_filter", 2):
        staff.list_staff_members(store, nickname="olive")  # type: ignore[call-arg]
    with raises_code(ValidationError, "invalid_filter", 2):
        staff.list_staff_members(store, staff_role=7)  # type: ignore[arg-type]


def test_unique_email_insert_guards(store: Store, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """The UNIQUE-constraint race maps to email_taken; other faults re-raise."""
    import sqlite3

    from astrovault import registry_common as rc
    from astrovault.registry_shapes import insert_audited

    values = {"code": "op-1", "email": "op-1@example.org"}
    with raises_code(ValidationError, "unknown_table", 2):
        insert_audited(
            store,
            "audit_log",
            "staff_member",
            values,
            actor=ACTOR,
            detail={},
            unique_email=True,
        )

    def email_race(*_args: object, **_kwargs: object) -> int:
        raise sqlite3.IntegrityError("UNIQUE constraint failed: staff_members.email")

    monkeypatch.setattr(rc, "insert_row", email_race)
    with raises_code(ConflictError, "email_taken", 1):
        insert_audited(
            store,
            "staff_members",
            "staff_member",
            values,
            actor=ACTOR,
            detail={},
            unique_email=True,
        )

    def other_fault(*_args: object, **_kwargs: object) -> int:
        raise sqlite3.IntegrityError("CHECK constraint failed: max_shift_minutes")

    monkeypatch.setattr(rc, "insert_row", other_fault)
    with pytest.raises(sqlite3.IntegrityError):
        insert_audited(store, "staff_members", "staff_member", values, actor=ACTOR, detail={})
