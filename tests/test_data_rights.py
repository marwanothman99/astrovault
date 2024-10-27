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
