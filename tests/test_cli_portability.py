"""CLI surface for export/import/backup and strict permission groups."""

from __future__ import annotations

from pathlib import Path

import pytest

from astrovault.cli import main
from astrovault.schema import LATEST_VERSION
from tests.conftest import run_cmd, run_json, run_parse, seed_network_cli


def test_export_import_cli_round_trip(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "n.db"
    seed_network_cli(db, capsys)
    bundle = tmp_path / "bundle.json"
    code, summary = run_parse(db, capsys, f"export --output {bundle}")
    assert code == 0
    assert summary["counts"]["sites"] == 1 and summary["counts"]["proposals"] == 1
    fresh = tmp_path / "fresh.db"
    # The seeded proposal is accepted; decisions downgrade with a warning.
    code, report = run_parse(fresh, capsys, f"import {bundle}")
    assert code == 1
    assert report["failures"] == [] and report["applied"] >= 8 and report["warnings"]
    payload = run_json(fresh, capsys, "site list")
    assert payload["total"] == 1
    # Re-import without --update-existing: duplicates, all-or-nothing, exit 1.
    code, report = run_parse(fresh, capsys, f"import {bundle}")
    assert code == 1
    assert report["applied"] == 0 and report["failures"]
    assert run_cmd(fresh, f"import --update-existing {bundle}", capsys=capsys) == 1
    code, report = run_parse(fresh, capsys, f"import --dry-run --update-existing {bundle}")
    assert code == 1
    assert report["dry_run"] is True and report["applied"] == 0


def test_export_stdout_and_csv_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "n.db"
    seed_network_cli(db, capsys)
    code, bundle = run_parse(db, capsys, "export --entities sites")
    assert code == 0
    assert list(bundle["entities"]) == ["sites"]
    assert run_cmd(db, "export --format csv --entity telescopes") == 0
    lines = capsys.readouterr().out.splitlines()
    assert lines[0].startswith("code,site_code,name")
    assert "tel-1" in lines[1]
    csv_path = tmp_path / "telescopes.csv"
    csv_path.write_text("\n".join(lines) + "\n")
    fresh = tmp_path / "fresh.db"
    seed_network_cli(fresh, capsys)
    assert (
        run_cmd(
            fresh,
            f"import --format csv --entity telescopes --update-existing {csv_path}",
            capsys=capsys,
        )
        == 0
    )


def test_import_envelope_error_exit_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "n.db"
    bad = tmp_path / "bad.json"
    bad.write_text('{"format": "astrovault-bundle", "format_version": 99, "entities": {}}')
    assert run_cmd(db, f"import {bad}") == 2
    assert "format_version_mismatch" in capsys.readouterr().err
    assert run_cmd(db, f"import {tmp_path / 'missing.json'}", capsys=capsys) == 2


def test_backup_cli_cycle(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = tmp_path / "n.db"
    seed_network_cli(db, capsys)
    backup_path = tmp_path / "backups" / "nightly.db"
    code, created = run_parse(db, capsys, f"backup create {backup_path}")
    assert code == 0
    assert created["sha256"] and created["schema_version"] == LATEST_VERSION
    assert run_cmd(db, f"backup create {backup_path}", capsys=capsys) == 1
    payload = run_json(db, capsys, f"backup list {backup_path.parent}")
    assert payload["total"] == 1 and payload["records"][0]["exists"] is True
    payload = run_json(db, capsys, f"backup info {backup_path}")
    assert payload["verified"] is True
    restored = tmp_path / "restored.db"
    assert run_cmd(db, f"backup restore {backup_path} --target {restored}", capsys=capsys) == 0
    payload = run_json(restored, capsys, "health")
    assert payload["status"] == "ok" and payload["counts"]["sites"] == 1
    # Restoring over the live database needs both flags.
    assert run_cmd(db, f"backup restore {backup_path}", capsys=capsys) == 1
    assert run_cmd(db, f"backup restore --force --yes {backup_path}", capsys=capsys) == 0


def test_strict_import_and_backup_permissions(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    db = str(tmp_path / "n.db")

    def run(actor: str, *argv: str, drain: bool = False) -> int:
        code = main(["--db", db, "--actor", actor, "--strict-actors", *argv])
        if drain:
            capsys.readouterr()
        return code

    assert run("anyone", "actor", "create", "root", "--name", "Root", "--role", "admin") == 0
    assert run("root", "actor", "create", "op-1", "--name", "Op", "--role", "operator") == 0
    assert (
        run("root", "actor", "create", "bill-1", "--name", "Bill", "--role", "billing", drain=True)
        == 0
    )
    bundle = str(tmp_path / "b.json")
    # Operator holds import; billing does not. Neither holds backup (admin only).
    assert run("op-1", "export", "--output", bundle) == 0
    assert run("bill-1", "export", "--output", bundle) == 1
    assert run("op-1", "backup", "create", str(tmp_path / "x.db")) == 1
    assert run("root", "backup", "create", str(tmp_path / "x.db"), drain=True) == 0
