"""Backup/restore: round-trip, checksum, overwrite guards, permissions."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

from astrovault import backup, sites
from astrovault.errors import ConflictError, ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code
from tests.test_portability import seed_rich


def mode(path: Path) -> int:
    return stat.S_IMODE(os.stat(path).st_mode)


def test_backup_restore_round_trip(store: Store, tmp_path: Path) -> None:
    seed_rich(store)
    target = tmp_path / "backups" / "nightly.db"
    result = backup.create_backup(store, actor=ACTOR, output=str(target))
    assert result["schema_version"] == 7 and result["size_bytes"] == target.stat().st_size
    assert mode(target) == 0o600
    sidecar = Path(f"{target}.meta.json")
    assert mode(sidecar) == 0o600
    metadata = json.loads(sidecar.read_text())
    assert metadata["sha256"] == result["sha256"]
    info, _kind, code = backup.backup_info(store, path=str(target))
    assert code == 0 and info["verified"] is True
    restored = tmp_path / "restored.db"
    outcome = backup.restore_backup(store, actor=ACTOR, backup=str(target), target=str(restored))
    assert outcome["restored_schema_version"] == 7
    assert mode(restored) == 0o600
    with Store(restored) as check:
        assert sites.get_site(check, "cerro")["name"] == "=Cerro Alto"
        actions = [r["action"] for r in check.query("SELECT action FROM audit_log")]
        assert "backup.restore" in actions
    actions = [r["action"] for r in store.query("SELECT action FROM audit_log")]
    assert "backup.create" in actions


def test_backup_refuses_overwrite_and_same_path(store: Store, tmp_path: Path) -> None:
    target = tmp_path / "b.db"
    backup.create_backup(store, actor=ACTOR, output=str(target))
    with raises_code(ConflictError, "backup_exists", 1):
        backup.create_backup(store, actor=ACTOR, output=str(target))
    backup.create_backup(store, actor=ACTOR, output=str(target), force=True)
    with raises_code(ValidationError, "backup_same_path", 2):
        backup.create_backup(store, actor=ACTOR, output=str(store.path))


def test_checksum_tamper_refused_and_original_untouched(store: Store, tmp_path: Path) -> None:
    seed_rich(store)
    target = tmp_path / "b.db"
    backup.create_backup(store, actor=ACTOR, output=str(target))
    with target.open("ab") as handle:
        handle.write(b"tamper")
    info, _kind, code = backup.backup_info(store, path=str(target))
    assert code == 1 and info["verified"] is False
    destination = tmp_path / "dest.db"
    with raises_code(ValidationError, "backup_checksum_mismatch", 2):
        backup.restore_backup(store, actor=ACTOR, backup=str(target), target=str(destination))
    assert not destination.exists()


def test_restore_overwrite_guards(store: Store, tmp_path: Path) -> None:
    seed_rich(store)
    target = tmp_path / "b.db"
    backup.create_backup(store, actor=ACTOR, output=str(target))
    destination = tmp_path / "dest.db"
    destination.write_bytes(b"existing")
    for kwargs in ({}, {"force": True}, {"yes": True}):
        with raises_code(ConflictError, "restore_target_exists", 1):
            backup.restore_backup(
                store, actor=ACTOR, backup=str(target), target=str(destination), **kwargs
            )
        assert destination.read_bytes() == b"existing"
    backup.restore_backup(
        store, actor=ACTOR, backup=str(target), target=str(destination), force=True, yes=True
    )
    with Store(destination) as check:
        assert check.exists("sites", "cerro")


def test_restore_over_open_database(store: Store, tmp_path: Path) -> None:
    seed_rich(store)
    target = tmp_path / "b.db"
    backup.create_backup(store, actor=ACTOR, output=str(target))
    sites.create_site(
        store,
        actor=ACTOR,
        code="later",
        name="Later",
        latitude_deg=0,
        longitude_deg=0,
        elevation_m=0,
    )
    backup.restore_backup(store, actor=ACTOR, backup=str(target), force=True, yes=True)
    with Store(store.path) as check:
        assert check.exists("sites", "cerro")
        assert not check.exists("sites", "later")


def test_backup_list_and_sidecar_problems(store: Store, tmp_path: Path) -> None:
    backup.create_backup(store, actor=ACTOR, output=str(tmp_path / "a.db"))
    (tmp_path / "broken.db.meta.json").write_text("{nope")
    (rows, total), kind, code = backup.list_backups(store, directory=str(tmp_path))
    assert kind == "rows" and total == 2 and code == 1
    assert rows[0]["exists"] is True
    assert rows[1]["error"] == "backup_sidecar_invalid"
    with raises_code(ValidationError, "backup_directory_missing", 2):
        backup.list_backups(store, directory=str(tmp_path / "nope"))
    with raises_code(ValidationError, "backup_sidecar_missing", 2):
        backup.backup_info(store, path=str(tmp_path / "ghost.db"))
    with raises_code(ValidationError, "backup_not_found", 2):
        backup.restore_backup(
            store, actor=ACTOR, backup=str(tmp_path / "ghost.db"), target=str(tmp_path / "x.db")
        )
