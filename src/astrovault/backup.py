"""Backup and restore: full-fidelity copies of the whole database.

``create`` uses SQLite's online backup API, so the copy is consistent even
while the database is open in WAL mode. The backup file is ``0600`` and a
sidecar ``<backup>.meta.json`` records format, creation time, schema
version, byte size, and SHA-256. ``restore`` verifies the checksum against
the sidecar before touching anything, restores to a temporary file in the
target directory, runs ``integrity_check`` and the schema-version check
there, and only then atomically renames over the target — a failed restore
leaves the original untouched. Overwriting an existing database requires
both ``--force`` and ``--yes``.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import sqlite3
import tempfile
from pathlib import Path

from astrovault import validation as v
from astrovault.errors import ConflictError, EnvironmentProblemError, ValidationError
from astrovault.schema import LATEST_VERSION
from astrovault.store import Row, Store

BACKUP_FORMAT = "astrovault-backup"
BACKUP_FORMAT_VERSION = 1
SIDECAR_SUFFIX = ".meta.json"


def _unlink_quietly(path: Path) -> None:
    for candidate in (path, *(Path(f"{path}{suffix}") for suffix in ("-wal", "-shm", "-journal"))):
        with contextlib.suppress(OSError):
            candidate.unlink(missing_ok=True)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def sidecar_path(backup: Path) -> Path:
    return Path(f"{backup}{SIDECAR_SUFFIX}")


def _write_sidecar(backup: Path, metadata: dict[str, object]) -> Path:
    sidecar = sidecar_path(backup)
    fd = os.open(sidecar, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(metadata, indent=2, sort_keys=True) + "\n")
    os.chmod(sidecar, 0o600)
    return sidecar


def read_sidecar(backup: Path) -> dict[str, object]:
    sidecar = sidecar_path(backup)
    if not sidecar.exists():
        raise ValidationError(
            f"backup metadata sidecar not found: {sidecar}", code="backup_sidecar_missing"
        )
    try:
        metadata = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(
            f"backup metadata sidecar is unreadable: {sidecar}: {exc}",
            code="backup_sidecar_invalid",
        ) from exc
    if not isinstance(metadata, dict) or metadata.get("format") != BACKUP_FORMAT:
        raise ValidationError(
            f"not a {BACKUP_FORMAT} sidecar: {sidecar}", code="backup_sidecar_invalid"
        )
    if metadata.get("format_version") != BACKUP_FORMAT_VERSION:
        raise ValidationError(
            f"unsupported backup format_version {metadata.get('format_version')!r}",
            code="format_version_mismatch",
        )
    return metadata


def create_backup(
    store: Store, *, actor: str, output: str, force: bool = False
) -> dict[str, object]:
    actor = v.require_actor(actor)
    if str(store.path) == ":memory:":
        raise EnvironmentProblemError(
            "cannot back up an in-memory database", code="backup_memory_database"
        )
    target = Path(output)
    if target.resolve() == store.path.resolve():
        raise ValidationError(
            "backup output must differ from the database", code="backup_same_path"
        )
    if target.exists() and not force:
        raise ConflictError(
            f"backup already exists: {target} (use --force to overwrite)",
            code="backup_exists",
        )
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        os.close(fd)
        os.chmod(target, 0o600)
        destination = sqlite3.connect(str(target))
        try:
            store.conn.backup(destination)
            # A backup is a standalone file: no WAL sidecars travel with it.
            destination.execute("PRAGMA journal_mode = DELETE")
        finally:
            destination.close()
        os.chmod(target, 0o600)
    except (OSError, sqlite3.Error) as exc:
        raise EnvironmentProblemError(
            f"cannot create backup {target}: {exc}", code="backup_unwritable"
        ) from exc
    metadata: dict[str, object] = {
        "format": BACKUP_FORMAT,
        "format_version": BACKUP_FORMAT_VERSION,
        "created_at": v.format_datetime(v.utc_now()),
        "schema_version": store.schema_version(),
        "size_bytes": target.stat().st_size,
        "sha256": _sha256(target),
        "source_name": store.path.name,
    }
    try:
        sidecar = _write_sidecar(target, metadata)
    except OSError as exc:
        raise EnvironmentProblemError(
            f"cannot write backup sidecar for {target}: {exc}", code="backup_unwritable"
        ) from exc
    with store.transaction():
        store.audit(
            actor,
            "backup.create",
            "backup",
            target.name,
            {"size_bytes": metadata["size_bytes"], "sha256": metadata["sha256"]},
        )
    return {"backup": str(target), "sidecar": str(sidecar), **metadata}


def backup_info(store: Store, *, path: str) -> tuple[dict[str, object], str, int]:
    """Sidecar metadata plus live verification of size and checksum."""
    del store  # reads files only; the store is the CLI handler shape
    backup = Path(path)
    metadata = read_sidecar(backup)
    info: dict[str, object] = {"backup": str(backup), **metadata}
    if not backup.exists():
        info.update({"exists": False, "verified": False})
        return info, "data", 1
    actual_size = backup.stat().st_size
    actual_sha = _sha256(backup)
    verified = actual_size == metadata.get("size_bytes") and actual_sha == metadata.get("sha256")
    info.update({"exists": True, "verified": verified, "actual_size_bytes": actual_size})
    return info, "data", 0 if verified else 1


def list_backups(store: Store, *, directory: str) -> tuple[tuple[list[Row], int], str, int]:
    """Rows for every sidecar in a directory; malformed ones flagged."""
    del store  # reads files only; the store is the CLI handler shape
    root = Path(directory)
    if not root.is_dir():
        raise ValidationError(f"not a directory: {directory}", code="backup_directory_missing")
    rows: list[Row] = []
    problems = 0
    for sidecar in sorted(root.glob(f"*{SIDECAR_SUFFIX}")):
        backup = Path(str(sidecar)[: -len(SIDECAR_SUFFIX)])
        try:
            metadata = read_sidecar(backup)
        except ValidationError as error:
            problems += 1
            rows.append({"backup": str(backup), "error": error.code, "message": error.message})
            continue
        rows.append(
            {
                "backup": str(backup),
                "created_at": metadata.get("created_at"),
                "schema_version": metadata.get("schema_version"),
                "size_bytes": metadata.get("size_bytes"),
                "sha256": metadata.get("sha256"),
                "exists": backup.exists(),
            }
        )
    return (rows, len(rows)), "rows", 1 if problems else 0


def _verify_database_file(path: Path) -> int:
    """integrity_check + schema version on a candidate file; return version."""
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            integrity = [str(row[0]) for row in conn.execute("PRAGMA integrity_check")]
            if integrity != ["ok"]:
                raise ValidationError(
                    f"backup integrity_check failed: {integrity}", code="backup_corrupt"
                )
            row = conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations").fetchone()
            version = int(row[0]) if row else 0
        finally:
            conn.close()
    except sqlite3.Error as exc:
        raise ValidationError(
            f"backup is not a usable database: {exc}", code="backup_corrupt"
        ) from exc
    if version > LATEST_VERSION:
        raise ValidationError(
            f"backup schema_version {version} is newer than this build ({LATEST_VERSION})",
            code="schema_version_too_new",
        )
    return version


def restore_backup(
    store: Store,
    *,
    actor: str,
    backup: str,
    target: str | None = None,
    force: bool = False,
    yes: bool = False,
) -> dict[str, object]:
    actor = v.require_actor(actor)
    source = Path(backup)
    if not source.exists():
        raise ValidationError(f"backup not found: {source}", code="backup_not_found")
    metadata = read_sidecar(source)
    if _sha256(source) != metadata.get("sha256") or source.stat().st_size != metadata.get(
        "size_bytes"
    ):
        raise ValidationError(
            "backup checksum does not match its sidecar; refusing to restore",
            code="backup_checksum_mismatch",
        )
    destination = Path(target) if target else store.path
    if str(destination) == ":memory:":
        raise EnvironmentProblemError(
            "cannot restore over an in-memory database", code="restore_memory_database"
        )
    if destination.resolve() == source.resolve():
        raise ValidationError(
            "restore target must differ from the backup", code="restore_same_path"
        )
    if destination.exists() and not (force and yes):
        raise ConflictError(
            f"restore target exists: {destination} " "(use --force --yes to overwrite it)",
            code="restore_target_exists",
        )
    version = _verify_database_file(source)
    temp = destination.parent / f".{destination.name}.restore-pending"
    try:
        destination.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(
            dir=destination.parent, prefix=f".{destination.name}.restore-", suffix=".tmp"
        )
        temp = Path(temp_name)
        with os.fdopen(fd, "wb") as out, source.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1024 * 1024), b""):
                out.write(chunk)
        os.chmod(temp, 0o600)
        _verify_database_file(temp)
        # If the target is the open database, close it before the rename so
        # no live connection (or WAL sidecar) points at the replaced file.
        replacing_open = destination.resolve() == store.path.resolve()
        if replacing_open:
            store.close()
            for suffix in ("-wal", "-shm", "-journal"):
                Path(f"{destination}{suffix}").unlink(missing_ok=True)
        os.replace(temp, destination)
        os.chmod(destination, 0o600)
    except (OSError, sqlite3.Error) as exc:
        _unlink_quietly(temp)
        raise EnvironmentProblemError(
            f"cannot restore to {destination}: {exc}", code="restore_unwritable"
        ) from exc
    except BaseException:
        _unlink_quietly(temp)
        raise
    with Store(destination) as restored:
        with restored.transaction():
            restored.audit(
                actor,
                "backup.restore",
                "backup",
                source.name,
                {"target": str(destination), "schema_version": version},
            )
        restored_version = restored.schema_version()
    return {
        "backup": str(source),
        "target": str(destination),
        "schema_version": version,
        "restored_schema_version": restored_version,
        "sha256": metadata.get("sha256"),
    }
