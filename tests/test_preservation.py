"""Preservation: policies, copies, fixity audits, media migration."""

import hashlib
from pathlib import Path

from astrovault.archive import (
    archive_product,
    create_archive_location,
    get_archive_location,
    set_archive_location_status,
    withdraw_product,
)
from astrovault.archive_reports import archive_verify
from astrovault.copies import get_copy, list_copies, register_copy, remove_copy
from astrovault.errors import (
    ConflictError,
    EnvironmentProblemError,
    NotFoundError,
    PermissionDeniedError,
    StateError,
    ValidationError,
)
from astrovault.fixity import get_audit, list_audits, run_fixity_audit
from astrovault.media_migrations import (
    cancel_migration,
    execute_migration,
    get_migration,
    list_migrations,
    plan_migration,
)
from astrovault.preservation import (
    assign_policy,
    compliance_report,
    create_policy,
    get_policy,
    list_policies,
    refresh_due_report,
    set_policy_status,
)
from astrovault.products import get_product, validate_product
from astrovault.schema import LATEST_VERSION
from tests.conftest import (
    ACTOR,
    call_with,
    raises_code,
    store_at_latest,
    store_at_schema,
    table_names,
)
from tests.test_products import product


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def used(store, location):  # type: ignore[no-untyped-def]
    return get_archive_location(store, location)["used_bytes"]


def register(store, location, role, product_code="raw-1"):  # type: ignore[no-untyped-def]
    return register_copy(
        store, actor=ACTOR, product_code=product_code, location_code=location, copy_role=role
    )


def plan(store, code="mig-1", actor="planner", **overrides):  # type: ignore[no-untyped-def]
    defaults = {"from_location_code": "tape-1", "to_location_code": "disk-1"}
    return plan_migration(store, actor=actor, code=code, **{**defaults, **overrides})


def assign(store, policy_code="pol-1", product_code="raw-1"):  # type: ignore[no-untyped-def]
    return assign_policy(store, actor=ACTOR, product_code=product_code, policy_code=policy_code)


def execute(store, code="mig-1", actor="executor", **overrides):  # type: ignore[no-untyped-def]
    return execute_migration(store, actor=actor, code=code, **overrides)


def audit(store, code, **overrides):  # type: ignore[no-untyped-def]
    return run_fixity_audit(store, actor=ACTOR, code=code, policy_code="pol-1", **overrides)


def test_migration_16_upgrade_backfills_primary_copies(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    path = Path(tmp_path) / "upgrade.db"
    with store_at_schema(path, monkeypatch, 15) as store:
        assert store.schema_version() == 15
        assert "product_copies" not in table_names(store)
        store.conn.execute(
            "INSERT INTO archive_locations(code, name, medium, capacity_bytes, "
            "used_bytes, status, notes, created_at, updated_at) VALUES "
            "('tape-1', 'Tape', 'tape', 10000, 3000, 'active', '', "
            "'2020-01-01T00:00:00Z', '2020-01-01T00:00:00Z')"
        )
        for code, status, location, archived_at in (
            ("raw-1", "archived", "tape-1", "2021-06-01T00:00:00Z"),
            ("raw-2", "validated", None, None),
            ("raw-3", "withdrawn", "tape-1", "2021-01-01T00:00:00Z"),
        ):
            store.conn.execute(
                "INSERT INTO data_products(code, product_type, pipeline_name, "
                "pipeline_version, file_path, size_bytes, checksum_sha256, status, "
                "archive_location_code, archived_at, created_by, notes, created_at, "
                "updated_at) VALUES (?, 'raw', 'ingest', '1', ?, 3000, ?, ?, ?, ?, "
                "'ops', '', '2021-01-01T00:00:00Z', '2021-01-01T00:00:00Z')",
                (code, f"data/{code}.fits", sha(code), status, location, archived_at),
            )
    with store_at_latest(path, monkeypatch) as store:
        assert store.schema_version() == LATEST_VERSION == 30
        assert {
            "preservation_policies",
            "product_copies",
            "fixity_audits",
            "media_migrations",
        } <= table_names(store)
        copies = store.query("SELECT * FROM product_copies ORDER BY product_code")
        # Only the archived product gains a primary copy; the validated
        # and withdrawn products do not, and used_bytes is unchanged
        # because the primary bytes were already counted.
        assert len(copies) == 1
        copy = copies[0]
        assert copy["product_code"] == "raw-1"
        assert copy["archive_location_code"] == "tape-1"
        assert copy["copy_role"] == "primary"
        assert copy["size_bytes"] == 3000 and copy["checksum_sha256"] == sha("raw-1")
        assert copy["fixity_status"] == "unknown"
        assert copy["last_fixity_check_at"] is None
        assert copy["created_by"] == "migration-16"
        assert copy["created_at"] == "2021-06-01T00:00:00Z"
        location = store.query_one("SELECT used_bytes FROM archive_locations")
        assert location is not None and location["used_bytes"] == 3000
        product = store.query_one(
            "SELECT preservation_policy_code FROM data_products WHERE code = 'raw-1'"
        )
        assert product is not None and product["preservation_policy_code"] is None


def seed_archived(store, code="raw-1", size=1000, capacity=100_000):  # type: ignore[no-untyped-def]
    """One archived product at tape-1 plus spare locations disk-1/off-1."""

    for loc, medium in (("tape-1", "tape"), ("disk-1", "disk"), ("off-1", "cloud")):
        create_archive_location(
            store, actor=ACTOR, code=loc, name=loc, medium=medium, capacity_bytes=capacity
        )
    product(store, code, size_bytes=size, checksum_sha256=sha(code))
    validate_product(store, actor=ACTOR, code=code)
    archive_product(store, actor=ACTOR, code=code, location_code="tape-1")
    return code


def test_archiving_writes_primary_copy_and_withdraw_removes_it(store, run_with_target) -> None:  # type: ignore[no-untyped-def]
    seed_archived(store, size=1000)
    copies = store.query("SELECT * FROM product_copies")
    assert len(copies) == 1
    assert copies[0]["copy_role"] == "primary"
    assert copies[0]["archive_location_code"] == "tape-1"
    assert copies[0]["created_by"] == ACTOR
    assert used(store, "tape-1") == 1000  # charged once
    report = archive_verify(store)
    assert report["ok"] is True
    (entry,) = [e for e in report["reconciliation"] if e["location_code"] == "tape-1"]  # type: ignore[union-attr]
    assert entry["copy_bytes"] == 0 and entry["copy_count"] == 1
    withdraw_product(store, actor=ACTOR, code="raw-1")
    assert store.query("SELECT * FROM product_copies") == []
    assert used(store, "tape-1") == 0


def test_archive_verify_flags_copy_ledger_drift(store, run_with_target) -> None:  # type: ignore[no-untyped-def]
    seed_archived(store, size=1000)
    with store.transaction():
        store.conn.execute("UPDATE product_copies SET size_bytes = 999")
    report = archive_verify(store)
    kinds = {(p["kind"], p["subject"]) for p in report["problems"]}  # type: ignore[union-attr]
    assert ("copy_snapshot_mismatch", "raw-1") in kinds
    with store.transaction():
        store.conn.execute("DELETE FROM product_copies")
    report = archive_verify(store)
    kinds = {(p["kind"], p["subject"]) for p in report["problems"]}  # type: ignore[union-attr]
    assert ("copy_missing_primary", "raw-1") in kinds


def make_policy(store, code="pol-1", **overrides):  # type: ignore[no-untyped-def]
    defaults = {
        "code": code,
        "name": "Standard preservation",
        "fixity_interval_days": 30,
        "media_refresh_years": 5,
        "copies_required": 3,
    }
    return call_with(store, create_policy, defaults, overrides)


def test_policy_lifecycle_and_assignment(store, run_with_target) -> None:  # type: ignore[no-untyped-def]
    seed_archived(store)
    created = make_policy(store)
    assert created["status"] == "active" and created["copies_required"] == 3
    with raises_code(ValidationError, "out_of_range"):
        make_policy(store, "pol-bad", copies_required=0)
    with raises_code(ConflictError, "preservation_policy_exists"):
        make_policy(store)
    rows, total = list_policies(store)
    assert total == 1 and rows[0]["code"] == "pol-1"
    assigned = assign(store)
    assert assigned["preservation_policy_code"] == "pol-1"
    with raises_code(NotFoundError, "preservation_policy_not_found"):
        assign(store, "ghost")
    set_policy_status(store, actor=ACTOR, code="pol-1", status="retired")
    assert get_policy(store, "pol-1")["status"] == "retired"
    with raises_code(ConflictError, "preservation_policy_not_active"):
        assign(store)
    unassigned = assign(store, None)
    assert unassigned["preservation_policy_code"] is None


def test_copy_registration_charges_capacity(store, run_with_target) -> None:  # type: ignore[no-untyped-def]
    seed_archived(store, size=1000)
    replica = register(store, "disk-1", "replica")
    assert replica["fixity_status"] == "unknown" and replica["size_bytes"] == 1000
    assert used(store, "disk-1") == 1000
    assert used(store, "tape-1") == 1000
    register(store, "off-1", "offsite")
    assert used(store, "off-1") == 1000
    rows, total = list_copies(store, product_code="raw-1")
    assert total == 3
    rows, total = list_copies(store, copy_role="offsite")
    assert total == 1 and rows[0]["archive_location_code"] == "off-1"
    assert get_copy(store, product_code="raw-1", location_code="disk-1")["copy_role"] == "replica"
    with raises_code(ConflictError, "copy_exists"):
        register(store, "disk-1", "offsite")
    removed = remove_copy(store, actor=ACTOR, product_code="raw-1", location_code="disk-1")
    with raises_code(ConflictError, "copy_primary_exists"):
        register(store, "disk-1", "primary")
    assert removed["freed_bytes"] == 1000
    assert used(store, "disk-1") == 0
    with raises_code(ConflictError, "copy_primary_removal"):
        remove_copy(store, actor=ACTOR, product_code="raw-1", location_code="tape-1")
    with raises_code(NotFoundError, "copy_not_found"):
        remove_copy(store, actor=ACTOR, product_code="raw-1", location_code="disk-1")


def test_copy_registration_refusals(store, run_with_target) -> None:  # type: ignore[no-untyped-def]
    seed_archived(store, size=60_000, capacity=150_000)
    # Shrink disk-1 to 100_000: one 60_000 replica fits, a second does not.
    with store.transaction():
        store.conn.execute(
            "UPDATE archive_locations SET capacity_bytes = 100000 WHERE code = 'disk-1'"
        )
    register(store, "disk-1", "replica")
    product(store, "raw-2", size_bytes=60_000, checksum_sha256=sha("raw-2"))
    validate_product(store, actor=ACTOR, code="raw-2")
    with raises_code(ConflictError, "product_not_archived"):
        register(store, "off-1", "replica", product_code="raw-2")

    archive_product(store, actor=ACTOR, code="raw-2", location_code="tape-1")
    with raises_code(ConflictError, "archive_capacity_exceeded"):
        register(store, "disk-1", "replica", product_code="raw-2")
    set_archive_location_status(store, actor=ACTOR, code="off-1", status="full")
    with raises_code(ConflictError, "archive_location_not_active"):
        register(store, "off-1", "offsite", product_code="raw-2")


def test_primary_copy_reregistration_recovers_ledger(store, run_with_target) -> None:  # type: ignore[no-untyped-def]
    seed_archived(store, size=1000)
    with store.transaction():
        store.conn.execute("DELETE FROM product_copies WHERE copy_role = 'primary'")
    with raises_code(ConflictError, "copy_primary_location"):
        register(store, "disk-1", "primary")
    recovered = register(store, "tape-1", "primary")
    assert recovered["copy_role"] == "primary"
    # No double charge: archiving already counted these bytes.
    assert used(store, "tape-1") == 1000


def test_compliance_report_exit_semantics(store, run_with_target) -> None:  # type: ignore[no-untyped-def]
    seed_archived(store, size=1000)
    make_policy(store)  # requires 3 copies incl. offsite
    report = compliance_report(store)
    assert report["ok"] is True and report["checked_products"] == 0
    assert report["unassigned_archived_count"] == 1
    assert report["unassigned_archived"] == ["raw-1"]
    assign(store)
    report = compliance_report(store)
    assert report["ok"] is False
    assert report["under_replicated_count"] == 1 and report["without_offsite_count"] == 1
    (row,) = report["non_compliant"]  # type: ignore[union-attr]
    assert row["copies"] == 1 and row["reasons"] == ["under_replicated", "no_offsite_copy"]
    register(store, "disk-1", "replica")
    register(store, "off-1", "offsite")
    report = compliance_report(store, policy_code="pol-1")
    assert report["ok"] is True and report["compliant_products"] == 1


def test_refresh_due_report(store, run_with_target) -> None:  # type: ignore[no-untyped-def]
    seed_archived(store, size=1000)
    make_policy(store, media_refresh_years=5)
    with store.transaction():
        store.conn.execute(
            "UPDATE archive_locations SET created_at = '2020-02-29T00:00:00Z' "
            "WHERE code = 'tape-1'"
        )
    report = refresh_due_report(store, policy_code="pol-1", as_of="2025-02-27")
    assert report["ok"] is True and report["refresh_due_count"] == 0
    # Leap-day creation clamps: due 2025-02-28, not 2025-03-01.
    report = refresh_due_report(store, policy_code="pol-1", as_of="2025-02-28")
    assert report["ok"] is False and report["refresh_due_holding_copies"] == 1
    (row,) = report["refresh_due"]  # type: ignore[union-attr]
    assert row["location_code"] == "tape-1" and row["refresh_due_on"] == "2025-02-28"
    assert row["copies"] == 1


def seed_assigned(store, size=1000):  # type: ignore[no-untyped-def]
    seed_archived(store, size=size)
    make_policy(store)
    assign(store)


def test_fixity_metadata_audit_and_due_window(store, run_with_target) -> None:  # type: ignore[no-untyped-def]
    seed_assigned(store)
    register(store, "disk-1", "replica")
    result = audit(store, "audit-1", at="2027-01-01T00:00:00Z")
    assert result["ok"] is True and result["mode"] == "metadata"
    assert result["checked_count"] == 2 and result["ok_count"] == 2
    assert get_audit(store, "audit-1")["status"] == "completed"
    rows, total = list_audits(store, policy_code="pol-1")
    assert total == 1 and rows[0]["code"] == "audit-1"
    # Exactly one interval later the copies are not yet due (older than
    # the interval is the rule); one second past it they are.
    result = audit(store, "audit-2", at="2027-01-31T00:00:00Z")
    assert result["checked_count"] == 0 and result["ok"] is True
    result = audit(store, "audit-3", at="2027-01-31T00:00:01Z")
    assert result["checked_count"] == 2
    # --all ignores the due window.
    result = audit(store, "audit-4", at="2027-01-31T00:00:02Z", check_all=True)
    assert result["checked_count"] == 2


def test_fixity_metadata_mismatch(store, run_with_target) -> None:  # type: ignore[no-untyped-def]
    seed_assigned(store)
    with store.transaction():
        store.conn.execute("UPDATE data_products SET size_bytes = 999 WHERE code = 'raw-1'")
    result = audit(store, "audit-1")
    assert result["ok"] is False and result["mismatch_count"] == 1
    (row,) = result["results"]  # type: ignore[union-attr]
    assert row["fixity_status"] == "mismatch"
    copy = store.query_one("SELECT fixity_status FROM product_copies")
    assert copy is not None and copy["fixity_status"] == "mismatch"


def test_fixity_file_audit_match_mismatch_missing(store, run_with_target, tmp_path) -> None:  # type: ignore[no-untyped-def]
    # raw-1 content is exactly its file bytes; checksum/size agree.
    content = b"fits-bytes-for-raw-1"
    seed_archived(store, size=len(content))
    # Rewrite the product/copy snapshot to the real content digest.
    with store.transaction():
        store.conn.execute(
            "UPDATE data_products SET checksum_sha256 = ? WHERE code = 'raw-1'",
            (sha(content.decode()),),
        )
        store.conn.execute(
            "UPDATE product_copies SET checksum_sha256 = ?", (sha(content.decode()),)
        )
    make_policy(store)
    assign(store)
    register(store, "disk-1", "replica")
    root = Path(tmp_path) / "archive-root"
    (root / "data").mkdir(parents=True)
    (root / "data" / "raw-1.fits").write_bytes(content)
    result = audit(store, "audit-1", root=str(root))
    assert result["ok"] is True and result["mode"] == "files" and result["ok_count"] == 2
    # Corrupt the file: same size, different bytes.
    (root / "data" / "raw-1.fits").write_bytes(b"X" * len(content))
    result = audit(store, "audit-2", root=str(root), check_all=True)
    assert result["ok"] is False and result["mismatch_count"] == 2
    # Remove the file: missing, not mismatch.
    (root / "data" / "raw-1.fits").unlink()
    result = audit(store, "audit-3", root=str(root), check_all=True)
    assert result["ok"] is False and result["missing_count"] == 2
    with raises_code(EnvironmentProblemError, "fixity_root_unusable", 2):
        audit(store, "audit-4", root=str(root / "ghost"))
    # A product path escaping the root is a mismatch, never followed.
    product(
        store,
        "raw-2",
        size_bytes=4,
        checksum_sha256=sha("raw-2"),
        file_path="../outside.fits",
    )
    validate_product(store, actor=ACTOR, code="raw-2")
    archive_product(store, actor=ACTOR, code="raw-2", location_code="tape-1")
    assign(store, "pol-1", product_code="raw-2")
    (Path(tmp_path) / "outside.fits").write_bytes(b"data")
    result = audit(store, "audit-5", root=str(root), check_all=True)
    escape = [r for r in result["results"] if r["product_code"] == "raw-2"]  # type: ignore[union-attr]
    assert escape[0]["fixity_status"] == "mismatch"
    assert "escapes" in escape[0]["detail"]


def test_fixity_audit_unreadable_file_fails_audit(
    store, run_with_target, tmp_path, monkeypatch
) -> None:  # type: ignore[no-untyped-def]
    seed_assigned(store, size=4)
    root = Path(tmp_path) / "root"
    (root / "data").mkdir(parents=True)
    (root / "data" / "raw-1.fits").write_bytes(b"data")
    real_open = Path.open

    def failing_open(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        if self.suffix == ".fits":
            raise PermissionError("injected read failure")
        return real_open(self, *args, **kwargs)

    monkeypatch.setattr(Path, "open", failing_open)
    with raises_code(EnvironmentProblemError, "fixity_read_failed", 2):
        audit(store, "audit-1", root=str(root))
    row = get_audit(store, "audit-1")
    assert row["status"] == "failed" and row["checked_count"] == 0


def seed_two_archived(store, size=1000, capacity=100_000):  # type: ignore[no-untyped-def]
    seed_archived(store, size=size, capacity=capacity)
    product(store, "raw-2", size_bytes=size, checksum_sha256=sha("raw-2"))
    validate_product(store, actor=ACTOR, code="raw-2")
    archive_product(store, actor=ACTOR, code="raw-2", location_code="tape-1")


def test_media_migration_plan_execute_segregation(store, run_with_target) -> None:  # type: ignore[no-untyped-def]
    seed_two_archived(store, size=1000)
    with raises_code(ValidationError, "same_location"):
        plan_migration(
            store,
            actor=ACTOR,
            code="mig-x",
            from_location_code="tape-1",
            to_location_code="tape-1",
        )
    planned = plan(store, "mig-1")
    assert planned["status"] == "planned"
    assert planned["planned_copies"] == 2 and planned["planned_bytes"] == 2000
    with raises_code(ConflictError, "media_migration_open_exists"):
        plan(store, "mig-2", to_location_code="off-1")
    with raises_code(PermissionDeniedError, "media_migration_segregation"):
        execute(store, actor="planner")
    result = execute(store, batch_size=1)
    assert result["ok"] is True and result["status"] == "completed"
    assert result["products_moved"] == 2 and result["bytes_moved"] == 2000
    assert used(store, "tape-1") == 0
    assert used(store, "disk-1") == 2000
    # Primary copies moved: the products' archive location followed.
    assert get_product(store, "raw-1")["archive_location_code"] == "disk-1"
    assert get_migration(store, "mig-1")["executed_by"] == "executor"
    rows, total = list_migrations(store, from_location_code="tape-1")
    assert total == 1 and rows[0]["code"] == "mig-1"


def test_media_migration_resumable_capacity_failure(store, run_with_target) -> None:  # type: ignore[no-untyped-def]
    seed_two_archived(store, size=1000, capacity=100_000)
    # Fill disk-1 so only one of the two 1000-byte copies fits: register
    # a replica there, then shrink capacity to leave 1000 free.
    register(store, "disk-1", "replica")
    remove_copy(store, actor=ACTOR, product_code="raw-1", location_code="disk-1")
    register(store, "off-1", "offsite", product_code="raw-2")
    with store.transaction():
        store.conn.execute(
            "UPDATE archive_locations SET capacity_bytes = 1000, used_bytes = 0 "
            "WHERE code = 'disk-1'"
        )
    plan(store, "mig-1")
    result = execute(store, batch_size=10)
    assert result["ok"] is False and result["status"] == "failed"
    assert result["products_moved"] == 1 and result["bytes_moved"] == 1000
    assert "bytes free" in str(result["failure_reason"])
    assert used(store, "tape-1") == 1000
    # Free destination space (operator expands the location) and resume:
    # only the remaining copy moves, progress is not double-counted.
    with store.transaction():
        store.conn.execute(
            "UPDATE archive_locations SET capacity_bytes = 100000, status = 'active' "
            "WHERE code = 'disk-1'"
        )
    result = execute(store)
    assert result["ok"] is True and result["status"] == "completed"
    assert result["products_moved"] == 2 and result["bytes_moved"] == 2000
    assert used(store, "tape-1") == 0
    assert used(store, "disk-1") == 2000


def test_media_migration_clash_cancel_and_refresh_gate(store, run_with_target) -> None:  # type: ignore[no-untyped-def]
    seed_archived(store, size=1000)
    make_policy(store, media_refresh_years=5)
    # tape-1 was created today: not due for refresh under the policy.
    with raises_code(ConflictError, "media_not_due_for_refresh"):
        plan(store, "mig-1", policy_code="pol-1")
    register(store, "disk-1", "replica")
    plan(store, "mig-1", policy_code="pol-1", force=True)
    result = execute(store)
    assert result["ok"] is False and result["status"] == "failed"
    assert "already has a replica copy" in str(result["failure_reason"])
    cancelled = cancel_migration(store, actor="planner", code="mig-1", reason="rethink")
    assert cancelled["status"] == "cancelled"
    with raises_code(StateError, "invalid_transition"):
        execute(store)


def test_withdraw_without_copy_ledger_frees_bytes(store, run_with_target) -> None:  # type: ignore[no-untyped-def]
    from astrovault.archive import adjust_used_bytes, get_archive_location, withdraw_product

    seed_archived(store, size=1000)
    with store.transaction():
        store.conn.execute("DELETE FROM product_copies")
    withdraw_product(store, actor=ACTOR, code="raw-1")
    assert used(store, "tape-1") == 0
    # The capacity backstop refuses a charge past capacity directly.
    location = get_archive_location(store, "tape-1")
    with raises_code(ConflictError, "archive_capacity_exceeded"), store.transaction():
        adjust_used_bytes(store, location, 100_001)


def test_copy_notes_and_assign_withdrawn_refusal(store, run_with_target) -> None:  # type: ignore[no-untyped-def]
    from astrovault.archive import withdraw_product

    seed_archived(store, size=1000)
    copy = register_copy(
        store,
        actor=ACTOR,
        product_code="raw-1",
        location_code="disk-1",
        copy_role="replica",
        notes="second site",
    )
    assert copy["notes"] == "second site"
    make_policy(store)
    withdraw_product(store, actor=ACTOR, code="raw-1")
    with raises_code(ConflictError, "product_withdrawn"):
        assign(store)


def test_compliance_reason_combinations(store, run_with_target) -> None:  # type: ignore[no-untyped-def]
    seed_archived(store, size=1000)
    make_policy(store, copies_required=2)
    assign(store)
    # Primary + replica meets the count but has no offsite copy.
    register(store, "disk-1", "replica")
    report = compliance_report(store)
    (row,) = report["non_compliant"]  # type: ignore[union-attr]
    assert row["reasons"] == ["no_offsite_copy"]
    # Primary + offsite under a three-copy policy is only under-replicated.
    make_policy(store, "pol-3", copies_required=3)
    assign(store, "pol-3")
    register(store, "off-1", "offsite")
    remove_copy(store, actor=ACTOR, product_code="raw-1", location_code="disk-1")
    report = compliance_report(store, policy_code="pol-3")
    (row,) = report["non_compliant"]  # type: ignore[union-attr]
    assert row["reasons"] == ["under_replicated"]


def test_fixity_verdict_variants(store, run_with_target, tmp_path) -> None:  # type: ignore[no-untyped-def]
    seed_assigned(store, size=4)
    with store.transaction():
        store.conn.execute("UPDATE product_copies SET checksum_sha256 = 'ZZZ'")
    result = audit(store, "audit-fmt")
    assert result["results"][0]["detail"] == "copy checksum is not lowercase sha256"  # type: ignore[index]
    with store.transaction():
        store.conn.execute("UPDATE product_copies SET checksum_sha256 = ?", (sha("different"),))
    result = audit(store, "audit-snap", check_all=True)
    assert "checksum snapshot disagrees" in result["results"][0]["detail"]  # type: ignore[index]
    root = Path(tmp_path) / "root"
    (root / "data" / "raw-1.fits").mkdir(parents=True)
    result = audit(store, "audit-dir", root=str(root), check_all=True)
    assert result["results"][0]["detail"] == "path under the audit root is not a file"  # type: ignore[index]
    (root / "data" / "raw-1.fits").rmdir()
    (root / "data" / "raw-1.fits").write_bytes(b"longer-than-four")
    result = audit(store, "audit-size", root=str(root), check_all=True)
    assert "file is 16 bytes" in result["results"][0]["detail"]  # type: ignore[index]


def test_media_migration_due_policy_and_inactive_destination(store, run_with_target) -> None:  # type: ignore[no-untyped-def]
    seed_archived(store, size=1000)
    register(store, "disk-1", "replica")
    make_policy(store, media_refresh_years=5)
    with store.transaction():
        store.conn.execute(
            "UPDATE archive_locations SET created_at = '2019-01-01T00:00:00Z' "
            "WHERE code = 'disk-1'"
        )
    # Due under the policy: planning the replica's move needs no force,
    # and moving a non-primary copy leaves the product location alone.
    planned = plan(
        store,
        "mig-replica",
        from_location_code="disk-1",
        to_location_code="off-1",
        policy_code="pol-1",
    )
    assert planned["planned_copies"] == 1
    result = execute(store, "mig-replica")
    assert result["ok"] is True and used(store, "off-1") == 1000
    assert get_product(store, "raw-1")["archive_location_code"] == "tape-1"
    # Destination retired between plan and execute: partial failure.
    plan(store, "mig-2", to_location_code="disk-1")
    set_archive_location_status(store, actor=ACTOR, code="disk-1", status="retired")
    result = execute(store, "mig-2")
    assert result["ok"] is False and result["status"] == "failed"
    assert "not active" in str(result["failure_reason"])
