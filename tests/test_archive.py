import pytest

from astrovault.archive import (
    archive_product,
    create_archive_location,
    get_archive_location,
    list_archive_locations,
    set_archive_location_status,
    withdraw_product,
)
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.products import create_product, product_access, validate_product
from astrovault.store import Store
from tests.conftest import ACTOR
from tests.test_calibration_frames import checksum
from tests.test_exposures import seed_run_with_target
from tests.test_products import product


def location(store: Store, code: str = "tape-1", **overrides: object) -> dict:
    kwargs: dict[str, object] = {
        "actor": ACTOR,
        "code": code,
        "name": "Tape Library One",
        "medium": "tape",
        "capacity_bytes": 3_000_000,
    }
    kwargs.update(overrides)
    return create_archive_location(store, **kwargs)  # type: ignore[arg-type]


def validated(store: Store, code: str, size: int) -> None:
    product(store, code, size_bytes=size)
    validate_product(store, actor=ACTOR, code=code)


def test_location_creation_and_listing(store: Store) -> None:
    created = location(store)
    assert created["used_bytes"] == 0 and created["free_bytes"] == 3_000_000
    assert created["status"] == "active"
    location(store, "disk-1", medium="disk", capacity_bytes=10)
    rows, total = list_archive_locations(store, medium="tape")
    assert total == 1 and rows[0]["code"] == "tape-1"
    with pytest.raises(ValidationError) as caught:
        location(store, "bad-1", medium="floppy")
    assert caught.value.code == "invalid_choice"
    with pytest.raises(ValidationError) as caught:
        location(store, "bad-2", capacity_bytes=0)
    assert caught.value.code == "out_of_range"
    with pytest.raises(ConflictError) as caught:
        location(store)
    assert caught.value.code == "archive_location_exists"
    with pytest.raises(NotFoundError) as caught:
        get_archive_location(store, "ghost")
    assert caught.value.code == "archive_location_not_found"


def test_archive_capacity_exact_bytes_and_full_transition(store: Store) -> None:
    seed_run_with_target(store)
    location(store, capacity_bytes=2_500_000)
    validated(store, "raw-1", 1_000_000)
    validated(store, "raw-2", 1_500_000)
    validated(store, "raw-3", 1)
    archived = archive_product(store, actor=ACTOR, code="raw-1", location_code="tape-1")
    assert archived["status"] == "archived"
    assert archived["archive_location_code"] == "tape-1"
    assert archived["archived_at"] is not None
    here = get_archive_location(store, "tape-1")
    assert here["used_bytes"] == 1_000_000 and here["free_bytes"] == 1_500_000
    archive_product(store, actor=ACTOR, code="raw-2", location_code="tape-1")
    here = get_archive_location(store, "tape-1")
    assert here["used_bytes"] == 2_500_000 and here["free_bytes"] == 0
    assert here["status"] == "full"  # filled exactly
    with pytest.raises(ConflictError) as caught:  # full location refuses
        archive_product(store, actor=ACTOR, code="raw-3", location_code="tape-1")
    assert caught.value.code == "archive_location_not_active"


def test_archive_capacity_exceeded_and_state_rules(store: Store) -> None:
    seed_run_with_target(store)
    location(store, capacity_bytes=100)
    validated(store, "raw-1", 101)
    with pytest.raises(ConflictError) as caught:
        archive_product(store, actor=ACTOR, code="raw-1", location_code="tape-1")
    assert caught.value.code == "archive_capacity_exceeded"
    assert "101" in caught.value.message and "100" in caught.value.message
    product(store, "raw-2", size_bytes=1)  # still produced, not validated
    with pytest.raises(StateError) as caught:
        archive_product(store, actor=ACTOR, code="raw-2", location_code="tape-1")
    assert caught.value.code == "invalid_transition"
    with pytest.raises(NotFoundError):
        archive_product(store, actor=ACTOR, code="raw-1", location_code="ghost")


def test_withdraw_frees_capacity_and_reopens_full_location(store: Store) -> None:
    seed_run_with_target(store)
    location(store, capacity_bytes=1000)
    validated(store, "raw-1", 1000)
    archive_product(store, actor=ACTOR, code="raw-1", location_code="tape-1")
    assert get_archive_location(store, "tape-1")["status"] == "full"
    withdrawn = withdraw_product(store, actor=ACTOR, code="raw-1", reason="bad calibration")
    assert withdrawn["status"] == "withdrawn"
    here = get_archive_location(store, "tape-1")
    assert here["used_bytes"] == 0 and here["free_bytes"] == 1000
    assert here["status"] == "active"
    with pytest.raises(StateError) as caught:  # withdrawn is terminal
        withdraw_product(store, actor=ACTOR, code="raw-1")
    assert caught.value.code == "already_in_state"
    with pytest.raises(StateError) as caught:  # requesting withdrawn: exit 1
        product_access(store, "raw-1", on_date="2027-03-01")
    assert caught.value.code == "product_withdrawn"
    assert caught.value.exit_code == 1
    # Withdrawing a never-archived product frees nothing.
    product(store, "raw-2", size_bytes=5)
    assert withdraw_product(store, actor=ACTOR, code="raw-2")["status"] == "withdrawn"
    assert get_archive_location(store, "tape-1")["used_bytes"] == 0


def test_location_retire_guard_and_derived_from_withdrawn(store: Store) -> None:
    seed_run_with_target(store)
    location(store)
    validated(store, "raw-1", 10)
    archive_product(store, actor=ACTOR, code="raw-1", location_code="tape-1")
    with pytest.raises(ConflictError) as caught:
        set_archive_location_status(store, actor=ACTOR, code="tape-1", status="retired")
    assert caught.value.code == "archive_location_in_use"
    withdraw_product(store, actor=ACTOR, code="raw-1")
    retired = set_archive_location_status(store, actor=ACTOR, code="tape-1", status="retired")
    assert retired["status"] == "retired"
    validated(store, "raw-2", 10)
    with pytest.raises(ConflictError) as caught:  # retired location refuses
        archive_product(store, actor=ACTOR, code="raw-2", location_code="tape-1")
    assert caught.value.code == "archive_location_not_active"
    with pytest.raises(ConflictError) as caught:  # nothing derives from withdrawn
        create_product(
            store,
            actor=ACTOR,
            code="cal-1",
            product_type="calibrated",
            pipeline_name="calibrate",
            pipeline_version="2",
            file_path="data/cal-1.fits",
            size_bytes=10,
            checksum_sha256=checksum(77),
            run_code="run-1",
            derived_from_code="raw-1",
        )
    assert caught.value.code == "parent_product_withdrawn"


def test_location_manual_full_and_accounting_mismatch(store: Store) -> None:
    seed_run_with_target(store)
    location(store, capacity_bytes=1000)
    full = set_archive_location_status(store, actor=ACTOR, code="tape-1", status="full")
    assert full["status"] == "full"  # operator may reserve a location
    set_archive_location_status(store, actor=ACTOR, code="tape-1", status="active")
    validated(store, "raw-1", 600)
    archive_product(store, actor=ACTOR, code="raw-1", location_code="tape-1")
    with store.transaction():  # corrupt accounting below the product size
        store.conn.execute("UPDATE archive_locations SET used_bytes = 10 WHERE code = 'tape-1'")
    with pytest.raises(ConflictError) as caught:
        withdraw_product(store, actor=ACTOR, code="raw-1")
    assert caught.value.code == "archive_accounting_mismatch"
