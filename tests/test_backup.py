"""Backup/restore: round-trip, checksum, overwrite guards, permissions."""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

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


def write_sidecar(backup_path: Path, **overrides: object) -> None:
    import hashlib

    metadata: dict[str, object] = {
        "format": "astrovault-backup",
        "format_version": 1,
        "created_at": "2026-12-22T00:00:00Z",
        "schema_version": 7,
        "size_bytes": backup_path.stat().st_size,
        "sha256": hashlib.sha256(backup_path.read_bytes()).hexdigest(),
        "source_name": "n.db",
    }
    metadata.update(overrides)
    Path(f"{backup_path}.meta.json").write_text(json.dumps(metadata))


def test_sidecar_format_guards(store: Store, tmp_path: Path) -> None:
    target = tmp_path / "b.db"
    target.write_bytes(b"data")
    write_sidecar(target, format="other")
    with raises_code(ValidationError, "backup_sidecar_invalid", 2):
        backup.read_sidecar(target)
    write_sidecar(target, format_version=99)
    with raises_code(ValidationError, "format_version_mismatch", 2):
        backup.read_sidecar(target)


def test_backup_memory_and_unwritable(
    store: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with Store(":memory:") as memory:
        with pytest.raises(Exception) as caught:
            backup.create_backup(memory, actor=ACTOR, output=str(tmp_path / "m.db"))
        assert caught.value.code == "backup_memory_database"  # type: ignore[attr-defined]
        with pytest.raises(Exception) as caught:
            backup.restore_backup(memory, actor=ACTOR, backup=str(tmp_path / "m.db"))
        assert caught.value.code in ("backup_not_found", "restore_memory_database")  # type: ignore[attr-defined]
    blocker = tmp_path / "file"
    blocker.write_text("x")
    with pytest.raises(Exception) as caught:
        backup.create_backup(store, actor=ACTOR, output=str(blocker / "b.db"))
    assert caught.value.code == "backup_unwritable"  # type: ignore[attr-defined]

    def boom(*_args: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(backup, "_write_sidecar", boom)
    with pytest.raises(Exception) as caught:
        backup.create_backup(store, actor=ACTOR, output=str(tmp_path / "side.db"))
    assert caught.value.code == "backup_unwritable"  # type: ignore[attr-defined]


def test_info_missing_backup_file(store: Store, tmp_path: Path) -> None:
    target = tmp_path / "gone.db"
    target.write_bytes(b"data")
    write_sidecar(target)
    target.unlink()
    info, _kind, code = backup.backup_info(store, path=str(target))
    assert code == 1 and info["exists"] is False and info["verified"] is False


def test_restore_corrupt_and_newer_schema(store: Store, tmp_path: Path) -> None:
    garbage = tmp_path / "garbage.db"
    garbage.write_bytes(b"not a database at all" * 10)
    write_sidecar(garbage)
    with raises_code(ValidationError, "backup_corrupt", 2):
        backup.restore_backup(
            store, actor=ACTOR, backup=str(garbage), target=str(tmp_path / "out.db")
        )
    newer = tmp_path / "newer.db"
    with Store(newer) as future:
        future.conn.execute("INSERT INTO schema_migrations VALUES (99, 't')")
    write_sidecar(newer, schema_version=99)
    with raises_code(ValidationError, "schema_version_too_new", 2):
        backup.restore_backup(
            store, actor=ACTOR, backup=str(newer), target=str(tmp_path / "out.db")
        )
    assert not (tmp_path / "out.db").exists()


def test_restore_same_path_and_unwritable(
    store: Store, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "b.db"
    backup.create_backup(store, actor=ACTOR, output=str(target))
    with raises_code(ValidationError, "restore_same_path", 2):
        backup.restore_backup(
            store, actor=ACTOR, backup=str(target), target=str(target), force=True, yes=True
        )
    blocker = tmp_path / "file"
    blocker.write_text("x")
    with pytest.raises(Exception) as caught:
        backup.restore_backup(
            store, actor=ACTOR, backup=str(target), target=str(blocker / "out.db")
        )
    assert caught.value.code == "restore_unwritable"  # type: ignore[attr-defined]

    def interrupt(*_args: object) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(backup.os, "replace", interrupt)
    destination = tmp_path / "dest.db"
    with pytest.raises(KeyboardInterrupt):
        backup.restore_backup(store, actor=ACTOR, backup=str(target), target=str(destination))
    assert not destination.exists()
    assert list(tmp_path.glob(".dest.db.restore-*")) == []


def test_restore_memory_target_and_integrity_failure(store: Store, tmp_path: Path) -> None:
    target = tmp_path / "b.db"
    backup.create_backup(store, actor=ACTOR, output=str(target))
    with Store(":memory:") as memory:
        with pytest.raises(Exception) as caught:
            backup.restore_backup(memory, actor=ACTOR, backup=str(target))
        assert caught.value.code == "restore_memory_database"  # type: ignore[attr-defined]
    # Damage a data page but keep the SQLite header: integrity_check fails.
    damaged = tmp_path / "damaged.db"
    with Store(damaged) as seed:
        from tests.test_portability import seed_rich

        seed_rich(seed)
    raw = bytearray(damaged.read_bytes())
    for offset in range(4096, min(len(raw), 8192)):
        raw[offset] ^= 0xFF
    damaged.write_bytes(bytes(raw))
    write_sidecar(damaged)
    with raises_code(ValidationError, "backup_corrupt", 2):
        backup.restore_backup(
            store, actor=ACTOR, backup=str(damaged), target=str(tmp_path / "out.db")
        )
