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
    with pytest.raises(RuntimeError):
        with store.transaction():
            store.conn.execute(
                "INSERT INTO institutions(code, name, created_at, updated_at) "
                "VALUES ('x-inst', 'X', 't', 't')"
            )
            raise RuntimeError("crash mid-write")
    assert store.query_one("SELECT code FROM institutions WHERE code = 'x-inst'") is None


def test_nested_transaction_joins_outer(store: Store) -> None:
    with pytest.raises(RuntimeError):
        with store.transaction():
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
    with store.transaction():
        with pytest.raises(ValidationError):
            store.audit("", "create", "site", "s1")
