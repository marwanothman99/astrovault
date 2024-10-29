"""Data rights: month arithmetic, cycle policy, embargo precedence."""

from datetime import date

import pytest

from astrovault.data_rights import add_months, set_cycle_proprietary_months
from astrovault.errors import ValidationError
from astrovault.products import create_product
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code
from tests.test_products import product


@pytest.mark.parametrize(
    ("start", "months", "expected"),
    [
        ("2027-01-31", 1, "2027-02-28"),  # clamp, not Mar 3
        ("2028-01-31", 1, "2028-02-29"),  # leap year clamp
        ("2027-03-31", 1, "2027-04-30"),
        ("2027-01-15", 12, "2028-01-15"),
        ("2027-12-15", 2, "2028-02-15"),
        ("2027-06-30", 0, "2027-06-30"),
        ("2027-08-31", 6, "2028-02-29"),
    ],
)
def test_add_months_clamps(start: str, months: int, expected: str) -> None:
    assert add_months(date.fromisoformat(start), months).isoformat() == expected


def test_product_embargo_from_cycle_policy(store: Store, run_with_target: Store) -> None:
    # run-1 starts 2027-03-01; default policy is 12 months.
    created = product(store)
    assert created["proprietary_until"] == "2028-03-01"


def test_explicit_embargo_wins_over_policy(store: Store, run_with_target: Store) -> None:
    created = product(store, proprietary_until="2027-06-30")
    assert created["proprietary_until"] == "2027-06-30"


def test_zero_policy_means_no_embargo(store: Store, run_with_target: Store) -> None:
    cycle = store.query_one("SELECT cycle_code FROM proposals WHERE code = 'prop-1'")
    assert cycle is not None
    set_cycle_proprietary_months(
        store, actor=ACTOR, cycle_code=str(cycle["cycle_code"]), proprietary_months=0
    )
    assert product(store)["proprietary_until"] is None


def test_policy_change_affects_future_products_only(store: Store, run_with_target: Store) -> None:
    first = product(store)
    cycle = store.query_one("SELECT cycle_code FROM proposals WHERE code = 'prop-1'")
    assert cycle is not None
    set_cycle_proprietary_months(
        store, actor=ACTOR, cycle_code=str(cycle["cycle_code"]), proprietary_months=6
    )
    second = product(store, "raw-2")
    assert first["proprietary_until"] == "2028-03-01"
    assert second["proprietary_until"] == "2027-09-01"
    with raises_code(ValidationError, "out_of_range"):
        set_cycle_proprietary_months(
            store, actor=ACTOR, cycle_code=str(cycle["cycle_code"]), proprietary_months=121
        )


def test_create_product_direct(store: Store, run_with_target: Store) -> None:
    row = create_product(
        store,
        actor=ACTOR,
        code="direct-1",
        product_type="raw",
        pipeline_name="ingest",
        pipeline_version="1.0",
        file_path="data/direct-1.fits",
        size_bytes=10,
        checksum_sha256="b" * 64,
        run_code="run-1",
    )
    assert row["proprietary_until"] == "2028-03-01"


def test_extension_segregation_and_atomic_move(store: Store, run_with_target: Store) -> None:
    from astrovault.data_rights import approve_extension, request_extension
    from astrovault.errors import PermissionDeniedError
    from astrovault.products import get_product

    product(store, proprietary_until="2027-01-31")
    row = request_extension(
        store, actor="pi-actor", product_code="raw-1", extension_months=1, reason="thesis"
    )
    assert row["previous_proprietary_until"] == "2027-01-31"
    with raises_code(PermissionDeniedError, "extension_segregation"):
        approve_extension(store, actor="pi-actor", extension_id=int(row["id"]))
    approved = approve_extension(store, actor="tac-chair", extension_id=int(row["id"]))
    # Jan 31 + 1 month clamps to Feb 28.
    assert approved["new_proprietary_until"] == "2027-02-28"
    assert get_product(store, "raw-1")["proprietary_until"] == "2027-02-28"


def test_extension_reject_stale_and_no_embargo(store: Store, run_with_target: Store) -> None:
    from astrovault.data_rights import (
        approve_extension,
        list_extensions,
        reject_extension,
        request_extension,
    )
    from astrovault.errors import ConflictError, StateError

    product(store, proprietary_until="2027-12-31")
    first = request_extension(
        store, actor="pi-actor", product_code="raw-1", extension_months=6, reason="a"
    )
    second = request_extension(
        store, actor="pi-actor", product_code="raw-1", extension_months=6, reason="b"
    )
    approve_extension(store, actor="tac-chair", extension_id=int(first["id"]))
    with raises_code(ConflictError, "extension_stale"):
        approve_extension(store, actor="tac-chair", extension_id=int(second["id"]))
    rejected = reject_extension(
        store, actor="tac-chair", extension_id=int(second["id"]), reason="enough"
    )
    assert rejected["status"] == "rejected"
    with raises_code(StateError, "invalid_transition"):
        approve_extension(store, actor="other", extension_id=int(second["id"]))
    rows, total = list_extensions(store, product_code="raw-1", status="approved")
    assert total == 1 and rows[0]["id"] == first["id"]
    # No embargo: zero policy product cannot be extended.
    cycle = store.query_one("SELECT cycle_code FROM proposals WHERE code = 'prop-1'")
    assert cycle is not None
    set_cycle_proprietary_months(
        store, actor=ACTOR, cycle_code=str(cycle["cycle_code"]), proprietary_months=0
    )
    product(store, "open-1")
    with raises_code(ConflictError, "no_embargo_to_extend"):
        request_extension(
            store, actor="pi-actor", product_code="open-1", extension_months=1, reason="x"
        )


def test_public_release_report(store: Store, run_with_target: Store) -> None:
    from astrovault.data_rights import public_release_report

    product(store, "soon-1", proprietary_until="2027-04-15")
    product(store, "later-1", proprietary_until="2028-01-01")
    product(store, "past-1", proprietary_until="2027-01-01")
    report = public_release_report(store, as_of="2027-04-01", within_days=30)
    assert report["upcoming_count"] == 1
    upcoming = report["upcoming"][0]  # type: ignore[index]
    assert upcoming["code"] == "soon-1" and upcoming["public_from"] == "2027-04-16"
    assert report["embargoed_count"] == 2 and report["public_count"] == 1
