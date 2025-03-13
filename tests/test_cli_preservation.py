"""CLI end-to-end: preservation, copies, fixity, media migration."""

import hashlib
from pathlib import Path

from tests.conftest import json_cmd, run_cmd, run_json


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def seed_archived_cli(db: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    for command in (
        "archive location-create tape-1 --name Tape --medium tape --capacity-bytes 100000",
        "archive location-create disk-1 --name Disk --medium disk --capacity-bytes 100000",
        "archive location-create off-1 --name Offsite --medium cloud --capacity-bytes 100000",
        f"product create raw-1 --type raw --pipeline ingest --pipeline-version 1 "
        f"--file data/raw-1.fits --size-bytes 1000 --checksum {sha('raw-1')} --run run-1",
        "product validate raw-1",
        "archive add raw-1 --location tape-1",
        "preservation create pol-1 --name Standard --fixity-interval-days 30 "
        "--media-refresh-years 5 --copies-required 3",
        "preservation assign --product raw-1 --policy pol-1",
    ):
        assert run_cmd(db, command, capsys=capsys) == 0, command


def test_preservation_cli_flow(db: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    seed_archived_cli(db, capsys)
    # One primary copy against a three-copy policy: partial answer.
    code, payload = json_cmd(db, capsys, "preservation compliance")
    assert code == 1 and payload["ok"] is False
    assert payload["under_replicated_count"] == 1
    assert (
        run_cmd(db, "copy register --product raw-1 --location disk-1 --role replica", capsys=capsys)
        == 0
    )
    assert (
        run_cmd(db, "copy register --product raw-1 --location off-1 --role offsite", capsys=capsys)
        == 0
    )
    code, payload = json_cmd(db, capsys, "preservation compliance --policy pol-1")
    assert code == 0 and payload["ok"] is True
    copies = run_json(db, capsys, "copy list --product raw-1")
    assert copies["total"] == 3
    shown = run_json(db, capsys, "copy show --product raw-1 --location off-1")
    assert shown["copy_role"] == "offsite"
    # Metadata fixity audit passes; a second audit finds nothing due.
    code, payload = json_cmd(db, capsys, "fixity audit audit-1 --policy pol-1")
    assert code == 0 and payload["checked_count"] == 3 and payload["mode"] == "metadata"
    code, payload = json_cmd(db, capsys, "fixity audit audit-2 --policy pol-1")
    assert code == 0 and payload["checked_count"] == 0
    audits = run_json(db, capsys, "fixity list --policy pol-1")
    assert audits["total"] == 2
    # Refresh-due: fresh locations are not due.
    code, payload = json_cmd(db, capsys, "preservation refresh-due --policy pol-1")
    assert code == 0 and payload["refresh_due_count"] == 0
    # Metrics and health carry the preservation summary.
    metrics = run_json(db, capsys, "metrics")
    assert metrics["preservation"]["product_copies"] == 3
    assert metrics["preservation"]["fixity_ok_copies"] == 3
    assert metrics["preservation"]["under_replicated_products"] == 0
    assert metrics["by_status"]["preservation_policy"] == {"active": 1}
    health = run_json(db, capsys, "health")
    assert health["counts"]["product_copies"] == 3
    assert health["preservation"]["active_preservation_policies"] == 1


def test_media_migration_cli_flow(db: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    seed_archived_cli(db, capsys)
    assert (
        run_cmd(
            db,
            "media-migration plan mig-1 --from tape-1 --to disk-1",
            actor="planner",
            capsys=capsys,
        )
        == 0
    )
    # The planner cannot execute their own migration.
    assert run_cmd(db, "media-migration execute mig-1", actor="planner", capsys=capsys) == 1
    code, payload = json_cmd(db, capsys, "media-migration execute mig-1", actor="executor")
    assert code == 0 and payload["status"] == "completed" and payload["products_moved"] == 1
    shown = run_json(db, capsys, "media-migration show mig-1")
    assert shown["executed_by"] == "executor"
    location = run_json(db, capsys, "archive location-show disk-1")
    assert location["used_bytes"] == 1000
    # Copy removal through the CLI frees bytes; policy status lifecycle.
    assert (
        run_cmd(db, "copy register --product raw-1 --location off-1 --role offsite", capsys=capsys)
        == 0
    )
    assert run_cmd(db, "copy remove --product raw-1 --location off-1", capsys=capsys) == 0
    assert run_json(db, capsys, "archive location-show off-1")["used_bytes"] == 0
    assert run_cmd(db, "preservation status pol-1 retired", capsys=capsys) == 0
    assert run_cmd(db, "preservation unassign --product raw-1", capsys=capsys) == 0
    code, payload = json_cmd(db, capsys, "preservation compliance")
    assert code == 0 and payload["unassigned_archived_count"] == 1
