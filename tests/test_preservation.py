"""Preservation: policies, copies, fixity audits, media migration."""

import hashlib
from pathlib import Path

from astrovault.schema import LATEST_VERSION
from tests.conftest import store_at_latest, store_at_schema, table_names


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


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
        assert store.schema_version() == LATEST_VERSION == 16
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
