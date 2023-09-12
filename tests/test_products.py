import pytest

from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.exposures import capture_exposure
from astrovault.products import (
    create_product,
    get_product,
    list_products,
    product_access,
    product_lineage,
    validate_product,
)
from astrovault.registry_common import Page
from astrovault.run_lifecycle import start_run
from astrovault.store import Store
from tests.conftest import ACTOR
from tests.test_calibration_frames import checksum
from tests.test_exposures import exposure, seed_run_with_target


def product(store: Store, code: str = "raw-1", **overrides: object) -> dict:
    kwargs: dict[str, object] = {
        "actor": ACTOR,
        "code": code,
        "product_type": "raw",
        "pipeline_name": "ingest",
        "pipeline_version": "1.0",
        "file_path": f"data/{code}.fits",
        "size_bytes": 1_000_000,
        "checksum_sha256": checksum(abs(hash(code)) % 10_000 + 1),
        "run_code": "run-1",
    }
    kwargs.update(overrides)
    return create_product(store, **kwargs)  # type: ignore[arg-type]


def test_product_creation_provenance_and_listing(store: Store) -> None:
    seed_run_with_target(store)
    taken = exposure(store)
    start_run(store, actor=ACTOR, code="run-1")
    capture_exposure(store, actor=ACTOR, exposure_id=int(taken["id"]))
    created = product(store, exposure_id=int(taken["id"]), run_code=None)
    assert created["status"] == "produced"
    assert created["run_code"] == "run-1"  # derived from the exposure
    assert created["created_by"] == ACTOR
    assert created["size_bytes"] == 1_000_000
    assert get_product(store, "raw-1")["pipeline_name"] == "ingest"
    rows, total = list_products(store, product_type="raw", run_code="run-1")
    assert total == 1 and rows[0]["code"] == "raw-1"
    rows, total = list_products(store, page=Page(search="ingest"))
    assert total == 1
    with pytest.raises(NotFoundError) as caught:
        get_product(store, "ghost")
    assert caught.value.code == "product_not_found"
    with pytest.raises(ConflictError) as caught:
        product(store)
    assert caught.value.code == "product_exists"


def test_product_provenance_rules(store: Store) -> None:
    seed_run_with_target(store)
    taken = exposure(store)
    with pytest.raises(ValidationError) as caught:
        product(store, run_code=None, exposure_id=None)
    assert caught.value.code == "provenance_required"
    with pytest.raises(NotFoundError) as caught:
        product(store, exposure_id=999, run_code=None)
    assert caught.value.code == "exposure_not_found"
    with pytest.raises(NotFoundError):
        product(store, run_code="run-9")
    # The exposure belongs to run-1; claiming a different run conflicts.
    with pytest.raises(ConflictError) as caught:
        product(store, "raw-2", exposure_id=int(taken["id"]), run_code="run-2")
    assert caught.value.code == "product_run_mismatch"


def test_product_validation_rules(store: Store) -> None:
    seed_run_with_target(store)
    cases = [
        ({"product_type": "movie"}, "invalid_choice"),
        ({"size_bytes": -1}, "out_of_range"),
        ({"size_bytes": True}, "invalid_integer"),
        ({"checksum_sha256": "xyz"}, "invalid_checksum"),
        ({"pipeline_name": " "}, "blank_field"),
        ({"proprietary_until": "2028-13-01"}, "invalid_date"),
    ]
    for index, (overrides, code) in enumerate(cases):
        with pytest.raises(ValidationError) as caught:
            product(store, f"bad-{index}", **overrides)
        assert caught.value.code == code, overrides
    assert product(store, "empty-1", size_bytes=0)["size_bytes"] == 0  # zero is allowed


def test_product_lineage_chain_and_cycle_guard(store: Store) -> None:
    seed_run_with_target(store)
    product(store, "raw-1")
    product(
        store,
        "cal-1",
        product_type="calibrated",
        derived_from_code="raw-1",
        pipeline_name="calibrate",
    )
    product(
        store, "stack-1", product_type="stack", derived_from_code="cal-1", pipeline_name="stacker"
    )
    lineage = product_lineage(store, "stack-1")
    assert lineage["depth"] == 2
    assert [row["code"] for row in lineage["ancestors"]] == ["cal-1", "raw-1"]  # type: ignore[union-attr]
    assert product_lineage(store, "raw-1")["depth"] == 0
    with pytest.raises(ValidationError) as caught:
        product(store, "self-1", product_type="reduced", derived_from_code="self-1")
    assert caught.value.code == "lineage_self_reference"
    with pytest.raises(ValidationError) as caught:
        product(store, "raw-2", derived_from_code="raw-1")
    assert caught.value.code == "raw_product_has_parent"
    with pytest.raises(NotFoundError):
        product(store, "orphan-1", product_type="reduced", derived_from_code="ghost")
    # A cycle cannot be built through the API (parents must already exist);
    # corrupt the chain directly and confirm both walks refuse it typed.
    with store.transaction():
        store.conn.execute(
            "UPDATE data_products SET derived_from_code = 'stack-1' WHERE code = 'raw-1'"
        )
    with pytest.raises(ConflictError) as caught:
        product_lineage(store, "stack-1")
    assert caught.value.code == "lineage_cycle"
    with pytest.raises(ConflictError) as caught:
        product(store, "child-1", product_type="catalogue", derived_from_code="cal-1")
    assert caught.value.code == "lineage_cycle"


def test_product_validate_and_access_embargo(store: Store) -> None:
    seed_run_with_target(store)
    product(store, "raw-1", proprietary_until="2027-12-31")
    assert validate_product(store, actor=ACTOR, code="raw-1")["status"] == "validated"
    with pytest.raises(StateError) as caught:
        validate_product(store, actor=ACTOR, code="raw-1")
    assert caught.value.code == "already_in_state"
    embargoed = product_access(store, "raw-1", on_date="2027-12-31")
    assert embargoed["access"] == "embargoed" and embargoed["public"] is False
    public = product_access(store, "raw-1", on_date="2028-01-01")
    assert public["access"] == "public" and public["public"] is True
    product(store, "open-1")
    assert product_access(store, "open-1", on_date="2027-03-01")["public"] is True


def test_lineage_depth_bound(store: Store, monkeypatch: pytest.MonkeyPatch) -> None:
    import astrovault.products as products_module

    seed_run_with_target(store)
    product(store, "raw-1")
    product(store, "cal-1", product_type="calibrated", derived_from_code="raw-1")
    product(store, "stack-1", product_type="stack", derived_from_code="cal-1")
    monkeypatch.setattr(products_module, "MAX_LINEAGE_DEPTH", 1)
    with pytest.raises(ConflictError) as caught:
        product_lineage(store, "stack-1")
    assert caught.value.code == "lineage_too_deep"
    with pytest.raises(ConflictError) as caught:
        product(store, "cat-1", product_type="catalogue", derived_from_code="stack-1")
    assert caught.value.code == "lineage_too_deep"
