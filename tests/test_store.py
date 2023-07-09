import os
import stat

import pytest

from astrovault.errors import NotFoundError, ValidationError
from astrovault.schema import LATEST_VERSION
from astrovault.store import Store


def test_migrations_apply_and_reopen(tmp_path) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "db.sqlite3"
    with Store(path) as store:
        assert store.schema_version() == LATEST_VERSION
    mode = stat.S_IMODE(os.stat(path).st_mode)
    assert mode == 0o600
    with Store(path) as store:
        assert store.schema_version() == LATEST_VERSION


def test_transaction_rolls_back_on_error(store: Store) -> None:
    with pytest.raises(RuntimeError), store.transaction():
        store.conn.execute(
            "INSERT INTO institutions(code, name, created_at, updated_at) "
            "VALUES ('x-inst', 'X', 't', 't')"
        )
        raise RuntimeError("crash mid-write")
    assert store.query_one("SELECT code FROM institutions WHERE code = 'x-inst'") is None


def test_nested_transaction_joins_outer(store: Store) -> None:
    with pytest.raises(RuntimeError), store.transaction():
        with store.transaction():
            store.conn.execute(
                "INSERT INTO institutions(code, name, created_at, updated_at) "
                "VALUES ('y-inst', 'Y', 't', 't')"
            )
        raise RuntimeError("outer fails after inner succeeded")
    assert not store.exists("institutions", "y-inst")


def test_fetch_missing_raises_typed(store: Store) -> None:
    with pytest.raises(NotFoundError) as caught:
        store.fetch("sites", "nowhere", "site")
    assert caught.value.code == "site_not_found"
    assert caught.value.exit_code == 1


def test_audit_requires_actor(store: Store) -> None:
    with store.transaction(), pytest.raises(ValidationError):
        store.audit("", "create", "site", "s1")


def test_failed_migration_leaves_no_cached_connection(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import astrovault.store as store_module
    from astrovault.errors import EnvironmentProblemError

    monkeypatch.setattr(store_module, "MIGRATIONS", ((1, ("CREATE TABLE broken (",)),))
    monkeypatch.setattr(store_module, "LATEST_VERSION", 1)
    store = Store(tmp_path / "broken.db")
    with pytest.raises(EnvironmentProblemError) as caught:
        store.connect()
    assert caught.value.code == "migration_failed"
    assert store._conn is None
    # A retry re-attempts (and re-fails) instead of reusing the dead handle.
    with pytest.raises(EnvironmentProblemError):
        store.connect()
    assert store._conn is None


def test_preexisting_loose_database_is_tightened(tmp_path) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "restored.db"
    path.touch()
    os.chmod(path, 0o644)
    with Store(path) as store:
        assert store.schema_version() == LATEST_VERSION
        assert stat.S_IMODE(os.stat(path).st_mode) == 0o600
        for suffix in ("-wal", "-shm"):
            sidecar = tmp_path / f"restored.db{suffix}"
            if sidecar.exists():
                assert stat.S_IMODE(os.stat(sidecar).st_mode) == 0o600
