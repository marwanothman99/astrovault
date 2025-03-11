import pytest

from astrovault.archive import archive_product, withdraw_product
from astrovault.archive_reports import archive_search, archive_verify, embargo_report
from astrovault.errors import ValidationError
from astrovault.exposures import capture_exposure
from astrovault.products import validate_product
from astrovault.run_lifecycle import start_run
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code
from tests.test_archive import location
from tests.test_exposures import exposure, seed_run_with_target
from tests.test_products import product


def seed_archive(store: Store) -> None:
    """Two archived products (one embargoed), one produced, one withdrawn."""
    seed_run_with_target(store)
    location(store, capacity_bytes=10_000_000)
    taken = exposure(store)
    start_run(store, actor=ACTOR, code="run-1")
    capture_exposure(store, actor=ACTOR, exposure_id=int(taken["id"]))
    product(
        store,
        "raw-1",
        exposure_id=int(taken["id"]),
        run_code=None,
        size_bytes=1000,
        proprietary_until="2027-01-01",
    )
    validate_product(store, actor=ACTOR, code="raw-1")
    archive_product(store, actor=ACTOR, code="raw-1", location_code="tape-1")
    product(
        store,
        "cal-1",
        product_type="calibrated",
        derived_from_code="raw-1",
        size_bytes=2000,
        proprietary_until="2027-12-31",
    )
    validate_product(store, actor=ACTOR, code="cal-1")
    archive_product(store, actor=ACTOR, code="cal-1", location_code="tape-1")
    product(store, "stack-1", product_type="stack", size_bytes=4000, proprietary_until="2027-01-01")
    product(store, "bad-1", size_bytes=500)
    withdraw_product(store, actor=ACTOR, code="bad-1", reason="corrupt")


def test_archive_search_filters(store: Store) -> None:
    seed_archive(store)
    rows, total = archive_search(store, target_code="m31")
    assert total == 1 and rows[0]["code"] == "raw-1" and rows[0]["target_code"] == "m31"
    rows, total = archive_search(store, run_code="run-1", status="archived")
    assert total == 2 and {row["code"] for row in rows} == {"raw-1", "cal-1"}
    rows, total = archive_search(store, product_type="stack")
    assert total == 1 and rows[0]["code"] == "stack-1"
    rows, total = archive_search(store, location_code="tape-1", status="withdrawn")
    assert total == 0  # bad-1 was never archived
    rows, total = archive_search(store, from_date="2999-01-01")
    assert total == 0 and rows == []
    rows, total = archive_search(store, limit=2, offset=0)
    assert total == 4 and len(rows) == 2
    with raises_code(ValidationError, "invalid_date_range"):
        archive_search(store, from_date="2027-02-01", to_date="2027-01-01")
    with pytest.raises(ValidationError):
        archive_search(store, product_type="movie")


def test_embargo_report_counts_and_bytes(store: Store) -> None:
    seed_archive(store)
    report = embargo_report(store, on_date="2027-06-01")
    assert report["public_count"] == 2  # raw-1, stack-1
    assert report["public_bytes"] == 5000
    assert report["embargoed_count"] == 1 and report["embargoed_bytes"] == 2000
    assert report["withdrawn_count"] == 1
    assert report["total_count"] == 4
    later = embargo_report(store, on_date="2028-01-01")
    assert later["embargoed_count"] == 0 and later["public_count"] == 3
    with pytest.raises(ValidationError):
        embargo_report(store, on_date="June 2027")


def test_archive_verify_clean_reconciliation(store: Store) -> None:
    seed_archive(store)
    report = archive_verify(store)
    assert report["ok"] is True and report["problem_count"] == 0
    assert report["checked"] == {
        "products": 4,
        "calibration_frames": 0,
        "archive_locations": 1,
        "product_copies": 2,
    }
    (entry,) = report["reconciliation"]  # type: ignore[union-attr]
    assert entry["used_bytes"] == 3000 == entry["archived_bytes"]
    assert entry["archived_count"] == 2 and entry["reconciled"] is True


def test_archive_verify_detects_corruption(store: Store) -> None:
    seed_archive(store)
    with store.transaction():
        # Simulate drift the API cannot produce: accounting, checksum, cycle.
        store.conn.execute(
            "UPDATE archive_locations SET used_bytes = used_bytes + 7 WHERE code = 'tape-1'"
        )
        store.conn.execute(
            "UPDATE data_products SET checksum_sha256 = 'ZZZ' WHERE code = 'stack-1'"
        )
        store.conn.execute(
            "UPDATE data_products SET derived_from_code = 'cal-1' WHERE code = 'raw-1'"
        )
        store.conn.execute(
            "UPDATE data_products SET archive_location_code = 'tape-1' WHERE code = 'stack-1'"
        )
    report = archive_verify(store)
    assert report["ok"] is False
    kinds = {(p["kind"], p["subject"]) for p in report["problems"]}  # type: ignore[union-attr]
    assert ("capacity_accounting", "tape-1") in kinds
    assert ("checksum_format", "stack-1") in kinds
    assert ("lineage_cycle", "raw-1") in kinds
    assert ("lineage_cycle", "cal-1") in kinds
    assert ("status_consistency", "stack-1") in kinds
    (entry,) = report["reconciliation"]  # type: ignore[union-attr]
    assert entry["used_bytes"] == 3007 and entry["archived_bytes"] == 3000
    assert entry["reconciled"] is False


def test_archive_verify_frame_provenance_and_missing_parent(store: Store) -> None:
    from astrovault.calibration_frames import record_calibration_frame
    from astrovault.calibration_plans import create_calibration_plan
    from tests.test_calibration_frames import checksum

    seed_archive(store)
    create_calibration_plan(
        store,
        actor=ACTOR,
        code="flat-nightly",
        instrument_code="cam-1",
        kind="flat",
        cadence="nightly",
        required_count=1,
        exposure_seconds="1",
    )
    record_calibration_frame(
        store,
        actor=ACTOR,
        plan_code="flat-nightly",
        captured_at="2027-03-01T19:00:00Z",
        file_path="cal/flat.fits",
        checksum_sha256=checksum(5),
    )
    store.conn.execute("PRAGMA foreign_keys = OFF")  # no-op inside a transaction
    with store.transaction():
        store.conn.execute("UPDATE calibration_frames SET checksum_sha256 = 'nope'")
        store.conn.execute("UPDATE data_products SET run_code = 'run-9' WHERE code = 'raw-1'")
        store.conn.execute(
            "UPDATE data_products SET derived_from_code = 'ghost' WHERE code = 'stack-1'"
        )
    store.conn.execute("PRAGMA foreign_keys = ON")
    report = archive_verify(store)
    kinds = {(p["kind"], p["subject"]) for p in report["problems"]}  # type: ignore[union-attr]
    assert ("checksum_format", "frame:1") in kinds
    assert ("provenance_mismatch", "raw-1") in kinds
    assert ("lineage_missing_parent", "stack-1") in kinds
    assert report["checked"]["calibration_frames"] == 1  # type: ignore[index]
