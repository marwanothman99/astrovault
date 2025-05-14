"""Data releases: lifecycle, embargo gate, manifest determinism/verify."""

import hashlib
import json

import pytest

from astrovault import release_manifest, releases
from astrovault.archive import archive_product, withdraw_product
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.products import validate_product
from astrovault.registry_common import Page
from astrovault.store import Store
from tests.conftest import ACTOR, call_with, make_location, raises_code
from tests.test_products import product


def make_release(store: Store, code: str = "dr1", **overrides: object) -> dict:
    defaults: dict[str, object] = {
        "code": code,
        "name": "Data Release One",
        "version_label": "DR1",
        "description": "First public release",
        "doi": "10.12345/astrovault.dr1",
    }
    return call_with(store, releases.create_release, defaults, overrides)


def validated_product(store: Store, code: str, **overrides: object) -> dict:
    row = product(store, code, **{"proprietary_until": "2027-01-31", **overrides})
    validate_product(store, actor=ACTOR, code=code)
    return row


def seed_release(store: Store) -> dict:
    """dr1 (draft) holding validated prod-b and prod-a, added b-first."""
    validated_product(store, "prod-b", size_bytes=200)
    validated_product(store, "prod-a", size_bytes=100)
    make_release(store)
    releases.add_release_item(store, actor=ACTOR, code="dr1", product_code="prod-b")
    releases.add_release_item(store, actor=ACTOR, code="dr1", product_code="prod-a")
    return releases.get_release(store, "dr1")


def test_create_get_list_and_validation(store: Store, run_with_target: Store) -> None:
    created = make_release(store)
    assert created["status"] == "draft" and created["item_count"] == 0
    assert created["total_bytes"] == 0 and created["doi"] == "10.12345/astrovault.dr1"
    assert releases.get_release(store, "dr1")["version_label"] == "DR1"
    rows, total = releases.list_releases(store, page=Page(search="DR1"))
    assert total == 1 and rows[0]["code"] == "dr1"
    rows, total = releases.list_releases(store, page=Page(status="published"))
    assert total == 0 and rows == []
    with raises_code(ConflictError, "release_exists"):
        make_release(store)
    with raises_code(NotFoundError, "release_not_found"):
        releases.get_release(store, "ghost")
    cases = [
        ({"doi": "doi:10.12345/x"}, "invalid_doi"),
        ({"doi": "10.123/x"}, "invalid_doi"),
        ({"doi": "10.12345/has space"}, "invalid_doi"),
        ({"version_label": "DR 1"}, "invalid_version_label"),
        ({"name": " "}, "blank_field"),
    ]
    for index, (overrides, code) in enumerate(cases):
        with raises_code(ValidationError, code, 2):
            make_release(store, f"bad-{index}", **overrides)
    bare = make_release(store, "dr2", doi=None, description="")
    assert bare["doi"] is None and bare["description"] == ""


def test_add_remove_item_rules(store: Store, run_with_target: Store) -> None:
    product(store, "raw-1", proprietary_until="2027-01-31")
    validated_product(store, "prod-a")
    make_location(store)
    validated_product(store, "prod-arch")
    archive_product(store, actor=ACTOR, code="prod-arch", location_code="tape-1")
    validated_product(store, "prod-gone")
    withdraw_product(store, actor=ACTOR, code="prod-gone", reason="bad")
    make_release(store)
    with raises_code(StateError, "release_item_not_ready", 1):
        releases.add_release_item(store, actor=ACTOR, code="dr1", product_code="raw-1")
    with raises_code(StateError, "release_item_not_ready"):
        releases.add_release_item(store, actor=ACTOR, code="dr1", product_code="prod-gone")
    with raises_code(NotFoundError, "product_not_found"):
        releases.add_release_item(store, actor=ACTOR, code="dr1", product_code="ghost")
    with raises_code(NotFoundError, "release_not_found"):
        releases.add_release_item(store, actor=ACTOR, code="ghost", product_code="prod-a")
    item = releases.add_release_item(store, actor=ACTOR, code="dr1", product_code="prod-a")
    assert item["added_by"] == ACTOR and item["product_status"] == "validated"
    archived = releases.add_release_item(store, actor=ACTOR, code="dr1", product_code="prod-arch")
    assert archived["product_status"] == "archived"
    with raises_code(ConflictError, "release_item_exists"):
        releases.add_release_item(store, actor=ACTOR, code="dr1", product_code="prod-a")
    rows, total = releases.list_release_items(store, code="dr1")
    assert total == 2 and [row["product_code"] for row in rows] == ["prod-a", "prod-arch"]
    removed = releases.remove_release_item(store, actor=ACTOR, code="dr1", product_code="prod-arch")
    assert removed["removed"] is True and removed["remaining_items"] == 1
    with raises_code(NotFoundError, "release_item_not_found"):
        releases.remove_release_item(store, actor=ACTOR, code="dr1", product_code="prod-arch")
    with raises_code(NotFoundError, "release_not_found"):
        releases.list_release_items(store, code="ghost")


def test_freeze_locks_items_and_requires_one(store: Store, run_with_target: Store) -> None:
    make_release(store, "empty-1")
    with raises_code(StateError, "release_empty"):
        releases.freeze_release(store, actor=ACTOR, code="empty-1")
    seed_release(store)
    frozen = releases.freeze_release(store, actor=ACTOR, code="dr1")
    assert frozen["status"] == "frozen" and frozen["frozen_by"] == ACTOR
    assert frozen["item_count"] == 2 and frozen["total_bytes"] == 300
    validated_product(store, "prod-c")
    with raises_code(StateError, "release_not_draft"):
        releases.add_release_item(store, actor=ACTOR, code="dr1", product_code="prod-c")
    with raises_code(StateError, "release_not_draft"):
        releases.remove_release_item(store, actor=ACTOR, code="dr1", product_code="prod-a")
    with raises_code(StateError, "already_in_state"):
        releases.freeze_release(store, actor=ACTOR, code="dr1")


def test_publish_embargo_refusal_lists_items(store: Store, run_with_target: Store) -> None:
    seed_release(store)
    with raises_code(StateError, "invalid_transition"):
        releases.publish_release(store, actor=ACTOR, code="dr1", published_on="2027-02-01")
    releases.freeze_release(store, actor=ACTOR, code="dr1")
    # Embargo runs through 2027-01-31 inclusive: that date still refuses.
    refused = releases.publish_release(store, actor=ACTOR, code="dr1", published_on="2027-01-31")
    assert refused["published"] is False and refused["status"] == "frozen"
    assert refused["manifest_sha256"] is None
    assert refused["embargoed_items"] == [
        {"product_code": "prod-a", "proprietary_until": "2027-01-31"},
        {"product_code": "prod-b", "proprietary_until": "2027-01-31"},
    ]
    assert releases.get_release(store, "dr1")["status"] == "frozen"
    published = releases.publish_release(store, actor=ACTOR, code="dr1", published_on="2027-02-01")
    assert published["published"] is True and published["embargoed_items"] == []
    release = releases.get_release(store, "dr1")
    assert release["status"] == "published" and release["published_on"] == "2027-02-01"
    assert release["published_by"] == ACTOR
    assert release["manifest_sha256"] == published["manifest_sha256"]
    with raises_code(StateError, "already_in_state"):
        releases.publish_release(store, actor=ACTOR, code="dr1", published_on="2027-02-02")
    with raises_code(ValidationError, "invalid_date", 2):
        releases.publish_release(store, actor=ACTOR, code="dr1", published_on="2027-13-01")


def test_publish_defaults_to_today_without_embargo(store: Store, run_with_target: Store) -> None:
    validated_product(store, "prod-open", proprietary_until=None)
    # An explicit None embargo falls back to the cycle policy, so clear it
    # directly: this test is about the publish-date default.
    with store.transaction():
        store.conn.execute(
            "UPDATE data_products SET proprietary_until = NULL WHERE code = 'prod-open'"
        )
    make_release(store)
    releases.add_release_item(store, actor=ACTOR, code="dr1", product_code="prod-open")
    releases.freeze_release(store, actor=ACTOR, code="dr1")
    published = releases.publish_release(store, actor=ACTOR, code="dr1")
    assert published["published"] is True and published["published_on"]


def test_manifest_determinism_and_verify_tamper(store: Store, run_with_target: Store) -> None:
    seed_release(store)
    manifest = release_manifest.release_manifest(store, "dr1")
    assert [item["product_code"] for item in manifest["items"]] == ["prod-a", "prod-b"]  # type: ignore[union-attr]
    payload = json.loads(str(manifest["manifest"]))
    assert payload["release"] == "dr1" and payload["doi"] == "10.12345/astrovault.dr1"
    assert [item["size_bytes"] for item in payload["items"]] == [100, 200]
    expected = hashlib.sha256(str(manifest["manifest"]).encode()).hexdigest()
    assert manifest["manifest_sha256"] == expected
    assert manifest["matches_stored"] is None and manifest["total_bytes"] == 300
    again = release_manifest.release_manifest(store, "dr1")
    assert again["manifest"] == manifest["manifest"]
    unverified = release_manifest.verify_release(store, "dr1")
    assert unverified["verified"] is False and unverified["reason"] == "not_published"
    releases.freeze_release(store, actor=ACTOR, code="dr1")
    releases.publish_release(store, actor=ACTOR, code="dr1", published_on="2027-02-01")
    verified = release_manifest.verify_release(store, "dr1")
    assert verified["verified"] is True and verified["reason"] == ""
    assert release_manifest.release_manifest(store, "dr1")["matches_stored"] is True
    with store.transaction():
        store.conn.execute("UPDATE data_products SET size_bytes = 101 WHERE code = 'prod-a'")
    tampered = release_manifest.verify_release(store, "dr1")
    assert tampered["verified"] is False and tampered["reason"] == "manifest_mismatch"
    assert tampered["stored_manifest_sha256"] != tampered["computed_manifest_sha256"]
    with store.transaction():
        store.conn.execute("UPDATE data_products SET size_bytes = 100 WHERE code = 'prod-a'")
        store.conn.execute(
            "UPDATE data_products SET checksum_sha256 = ? WHERE code = 'prod-b'",
            ("f" * 64,),
        )
    assert release_manifest.verify_release(store, "dr1")["verified"] is False


def test_withdraw_and_summary(store: Store, run_with_target: Store) -> None:
    assert release_manifest.release_summary(store)["release_count"] == 0
    seed_release(store)
    make_release(store, "dr2")
    releases.freeze_release(store, actor=ACTOR, code="dr1")
    summary = release_manifest.release_summary(store)
    assert summary["by_status"] == {"draft": 1, "frozen": 1, "published": 0, "withdrawn": 0}
    assert summary["items"] == 2 and summary["published_items"] == 0
    assert summary["frozen_embargoed_items"] == 2  # embargo runs to 2027-01-31
    releases.publish_release(store, actor=ACTOR, code="dr1", published_on="2027-02-01")
    summary = release_manifest.release_summary(store)
    assert summary["published_releases"] == 1 and summary["published_items"] == 2
    assert summary["published_bytes"] == 300
    withdrawn = releases.withdraw_release(store, actor=ACTOR, code="dr1", reason="superseded")
    assert withdrawn["status"] == "withdrawn" and withdrawn["withdrawal_reason"] == "superseded"
    assert release_manifest.verify_release(store, "dr1")["verified"] is True
    with raises_code(StateError, "already_in_state"):
        releases.withdraw_release(store, actor=ACTOR, code="dr1")
    draft_withdrawn = releases.withdraw_release(store, actor=ACTOR, code="dr2")
    assert draft_withdrawn["status"] == "withdrawn" and draft_withdrawn["withdrawal_reason"] == ""
    actions = [
        row["action"]
        for row in store.query("SELECT action FROM audit_log WHERE entity = 'release' ORDER BY id")
    ]
    assert actions == [
        "release.create",
        "release.add_item",
        "release.add_item",
        "release.create",
        "release.freeze",
        "release.publish",
        "release.withdraw",
        "release.withdraw",
    ]


@pytest.mark.parametrize("verb", ["freeze", "publish", "withdraw"])
def test_lifecycle_ghost_release(store: Store, verb: str) -> None:
    func = {
        "freeze": releases.freeze_release,
        "publish": releases.publish_release,
        "withdraw": releases.withdraw_release,
    }[verb]
    with raises_code(NotFoundError, "release_not_found"):
        func(store, actor=ACTOR, code="ghost")


def test_migration_15_upgrade_preserves_existing_data(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from pathlib import Path

    from astrovault.schema import LATEST_VERSION
    from tests.conftest import store_at_latest, store_at_schema, table_names

    path = Path(tmp_path) / "upgrade.db"
    with store_at_schema(path, monkeypatch, 14) as store:
        assert store.schema_version() == 14
        assert "data_releases" not in table_names(store)
        store.conn.execute(
            "INSERT INTO institutions(code, name, created_at, updated_at) "
            "VALUES ('astro-inst', 'Institute', 't', 't')"
        )
    with store_at_latest(path, monkeypatch) as store:
        assert store.schema_version() == LATEST_VERSION == 17
        names = table_names(store)
        assert {
            "data_releases",
            "release_items",
            "classification_projects",
            "classification_options",
            "classification_subjects",
            "classifications",
        } <= names
        row = store.query_one("SELECT name FROM institutions WHERE code = 'astro-inst'")
        assert row is not None and row["name"] == "Institute"


def test_summary_counts_frozen_embargoed_items(store: Store, run_with_target: Store) -> None:
    validated_product(store, "prod-future", proprietary_until="2999-12-31")
    validated_product(store, "prod-past", proprietary_until="2020-01-01")
    make_release(store, "dr-future", doi=None)
    releases.add_release_item(store, actor=ACTOR, code="dr-future", product_code="prod-future")
    releases.add_release_item(store, actor=ACTOR, code="dr-future", product_code="prod-past")
    releases.freeze_release(store, actor=ACTOR, code="dr-future")
    summary = release_manifest.release_summary(store)
    assert summary["frozen_embargoed_items"] == 1
    assert summary["by_status"]["frozen"] == 1  # type: ignore[index]
    manifest = release_manifest.release_manifest(store, "dr-future")
    assert manifest["doi"] is None and '"doi":null' in str(manifest["manifest"])
    refused = releases.publish_release(
        store, actor=ACTOR, code="dr-future", published_on="2027-02-01"
    )
    assert refused["embargoed_items"] == [
        {"product_code": "prod-future", "proprietary_until": "2999-12-31"}
    ]


def test_release_items_paging(store: Store, run_with_target: Store) -> None:
    seed_release(store)
    validated_product(store, "prod-c", size_bytes=50)
    releases.add_release_item(store, actor=ACTOR, code="dr1", product_code="prod-c")
    first, total = releases.list_release_items(store, code="dr1", limit=2, offset=0)
    assert total == 3 and [row["product_code"] for row in first] == ["prod-a", "prod-b"]
    rest, _total = releases.list_release_items(store, code="dr1", limit=2, offset=2)
    assert [row["product_code"] for row in rest] == ["prod-c"]
    assert releases.get_release(store, "dr1")["total_bytes"] == 350


def test_manifest_item_fields_and_release_search(store: Store, run_with_target: Store) -> None:
    seed_release(store)
    manifest = release_manifest.release_manifest(store, "dr1")
    items = manifest["items"]  # type: ignore[assignment]
    assert [item["file_path"] for item in items] == ["data/prod-a.fits", "data/prod-b.fits"]
    assert [item["product_type"] for item in items] == ["raw", "raw"]
    assert all(item["added_by"] == ACTOR for item in items)
    assert manifest["version_label"] == "DR1" and manifest["status"] == "draft"
    rows, total = releases.list_releases(store, page=Page(search="10.12345"))
    assert total == 1 and rows[0]["doi"] == "10.12345/astrovault.dr1"
    rows, total = releases.list_releases(store, page=Page(search="no-such-release"))
    assert total == 0 and rows == []


def test_withdraw_frozen_release_keeps_manifest_unstored(
    store: Store, run_with_target: Store
) -> None:
    seed_release(store)
    releases.freeze_release(store, actor=ACTOR, code="dr1")
    withdrawn = releases.withdraw_release(store, actor=ACTOR, code="dr1", reason="rethink")
    assert withdrawn["status"] == "withdrawn" and withdrawn["manifest_sha256"] is None
    assert withdrawn["published_on"] is None and withdrawn["item_count"] == 2
    verify = release_manifest.verify_release(store, "dr1")
    assert verify["verified"] is False and verify["reason"] == "not_published"
    with raises_code(StateError, "invalid_transition"):
        releases.publish_release(store, actor=ACTOR, code="dr1", published_on="2027-02-01")
    summary = release_manifest.release_summary(store)
    assert summary["published_releases"] == 0 and summary["published_items"] == 0


def test_manifest_canonical_bytes_exact(store: Store, run_with_target: Store) -> None:
    validated_product(
        store,
        "prod-only",
        size_bytes=42,
        checksum_sha256="b" * 64,
        proprietary_until="2020-06-30",
    )
    make_release(store, "dr-exact", version_label="2026.1", doi="10.99999/exact")
    releases.add_release_item(store, actor=ACTOR, code="dr-exact", product_code="prod-only")
    manifest = release_manifest.release_manifest(store, "dr-exact")
    expected_text = (
        '{"doi":"10.99999/exact","items":[{"checksum_sha256":"' + "b" * 64 + '",'
        '"product_code":"prod-only","size_bytes":42}],'
        '"release":"dr-exact","version_label":"2026.1"}\n'
    )
    assert manifest["manifest"] == expected_text
    assert manifest["manifest_sha256"] == hashlib.sha256(expected_text.encode()).hexdigest()
    assert manifest["total_bytes"] == 42 and manifest["item_count"] == 1
