"""SQLite persistence: connection, migrations, transactions, audit.

One transaction boundary per multi-row write: domain code opens
:meth:`Store.transaction`, which issues ``BEGIN IMMEDIATE`` so check-then-
write rules re-read inside the write lock. Nested calls join the outer
transaction instead of committing early. The database file is created
with ``0600`` permissions.
"""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Iterator, Mapping, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from astrovault.errors import missing, unusable
from astrovault.schema import CODE_TABLES, LATEST_VERSION, MIGRATIONS
from astrovault.sql_literals import EXISTS_BY_CODE_SQL, FETCH_BY_CODE_SQL
from astrovault.structured_log import log_mutation
from astrovault.validation_dates import format_datetime, utc_now
from astrovault.validation_text import require_actor

Row = dict[str, Any]


class Store:
    """A single SQLite database holding the whole observatory network."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._conn: sqlite3.Connection | None = None
        self._depth = 0
        self._savepoints = 0
        # Mutation log records buffered until the outermost commit, so
        # a rolled-back mutation never appears in the log stream.
        self._pending_mutation_logs: list[tuple[str, str, str]] = []

    def connect(self) -> sqlite3.Connection:
        if self._conn is not None:
            return self._conn
        try:
            if str(self.path) != ":memory:":
                self.path.parent.mkdir(parents=True, exist_ok=True)
                conn = sqlite3.connect(str(self.path), isolation_level=None)
                # Tighten unconditionally: a database restored from backup or
                # copied with loose permissions must not stay world-readable.
                os.chmod(self.path, 0o600)
            else:
                conn = sqlite3.connect(":memory:", isolation_level=None)
        except (OSError, sqlite3.Error) as exc:
            raise unusable("database_unusable", f"cannot open database {self.path}: {exc}") from exc
        conn.row_factory = sqlite3.Row
        self._conn = conn
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA busy_timeout = 5000")
            self._tighten_sidecars()
            self._migrate()
        except BaseException:
            # Never cache a half-initialised connection: a failed migration
            # must not leave a usable-looking store behind for the next call.
            conn.close()
            self._conn = None
            raise
        return conn

    def _tighten_sidecars(self) -> None:
        """WAL/journal sidecars hold the same data; keep them ``0600`` too."""
        if str(self.path) == ":memory:":
            return
        for suffix in ("-wal", "-shm", "-journal"):
            sidecar = Path(f"{self.path}{suffix}")
            if sidecar.exists():
                os.chmod(sidecar, 0o600)

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None
            self._depth = 0

    def __enter__(self) -> Store:
        self.connect()
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    @property
    def conn(self) -> sqlite3.Connection:
        return self.connect()

    def schema_version(self) -> int:
        row = self.conn.execute(
            "SELECT COALESCE(MAX(version), 0) AS v FROM schema_migrations"
        ).fetchone()
        return int(row["v"])

    def _migrate(self) -> None:
        conn = self._conn
        assert conn is not None  # noqa: S101 - internal invariant
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version INTEGER PRIMARY KEY, applied_at TEXT NOT NULL)"
        )
        applied = {int(r["version"]) for r in conn.execute("SELECT version FROM schema_migrations")}
        expected = list(range(1, LATEST_VERSION + 1))
        if sorted(applied) != expected[: len(applied)]:
            raise unusable(
                "schema_not_contiguous",
                f"schema migrations are not contiguous: applied {sorted(applied)}",
            )
        pending = [
            (version, statements) for version, statements in MIGRATIONS if version not in applied
        ]
        if not pending:
            return
        # All pending migrations apply in ONE transaction: the upgrade is
        # all-or-nothing, so a failure leaves the database exactly at its
        # previous version and a retry re-attempts the whole upgrade.
        # (Per-migration commits also cost one fsync each on a fresh
        # database, which dominated first-open time.) Table-rebuild
        # migrations need foreign keys off — the pragma is a no-op inside
        # a transaction, so toggle it around the BEGIN — and a
        # foreign_key_check before commit: the documented SQLite
        # procedure for changing a table's shape.
        conn.execute("PRAGMA foreign_keys = OFF")
        version = pending[0][0]
        try:
            conn.execute("BEGIN IMMEDIATE")
            try:
                stamp = format_datetime(utc_now())
                for version, statements in pending:
                    for statement in statements:
                        conn.execute(statement)
                    conn.execute(
                        "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                        (version, stamp),
                    )
                violations = conn.execute("PRAGMA foreign_key_check").fetchall()
                if violations:
                    raise unusable(
                        "migration_fk_violation",
                        f"migration {version} left {len(violations)} " "foreign key violation(s)",
                    )
                conn.execute("COMMIT")
            except BaseException:
                if conn.in_transaction:
                    conn.execute("ROLLBACK")
                raise
        except sqlite3.Error as exc:
            raise unusable("migration_failed", f"migration {version} failed: {exc}") from exc
        finally:
            conn.execute("PRAGMA foreign_keys = ON")

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        """Join-or-begin write transaction; only the outermost commits."""
        conn = self.conn
        if self._depth > 0:
            self._depth += 1
            try:
                yield conn
            finally:
                self._depth -= 1
            return
        conn.execute("BEGIN IMMEDIATE")
        self._depth = 1
        try:
            yield conn
        except BaseException:
            conn.execute("ROLLBACK")
            self._pending_mutation_logs.clear()
            raise
        else:
            conn.execute("COMMIT")
            pending, self._pending_mutation_logs = self._pending_mutation_logs, []
            for action, entity, entity_id in pending:
                log_mutation(action, entity, entity_id)
        finally:
            self._depth = 0

    @contextmanager
    def savepoint(self) -> Iterator[sqlite3.Connection]:
        """Per-row isolation inside an outer transaction (import).

        On failure only this row's writes roll back; the outer transaction
        decides whether the file as a whole commits. The savepoint name is
        generated here from a counter, never from caller input.
        """
        if self._depth == 0:
            raise unusable(
                "savepoint_without_transaction", "savepoint requires an open transaction"
            )
        self._savepoints += 1
        buffered = len(self._pending_mutation_logs)
        name = f"astrovault_sp_{self._savepoints}"
        conn = self.conn
        conn.execute(f"SAVEPOINT {name}")
        try:
            yield conn
        except BaseException:
            conn.execute(f"ROLLBACK TO {name}")
            conn.execute(f"RELEASE {name}")
            del self._pending_mutation_logs[buffered:]
            raise
        else:
            conn.execute(f"RELEASE {name}")

    def query(self, sql: str, params: Sequence[Any] | Mapping[str, Any] = ()) -> list[Row]:
        bound = params if isinstance(params, Mapping) else tuple(params)
        return [dict(row) for row in self.conn.execute(sql, bound).fetchall()]

    def query_one(self, sql: str, params: Sequence[Any] | Mapping[str, Any] = ()) -> Row | None:
        bound = params if isinstance(params, Mapping) else tuple(params)
        row = self.conn.execute(sql, bound).fetchone()
        return dict(row) if row is not None else None

    def fetch(self, table: str, code: str, label: str) -> Row:
        """Fetch one row by code from an allowlisted table or raise NotFound."""
        if table not in CODE_TABLES:
            raise unusable("unknown_table", f"unknown table {table!r}")
        row = self.query_one(FETCH_BY_CODE_SQL[table], (code,))
        if row is None:
            raise missing(f"{label}_not_found", f"{label} not found: {code}")
        return row

    def exists(self, table: str, code: str) -> bool:
        if table not in CODE_TABLES:
            raise unusable("unknown_table", f"unknown table {table!r}")
        row = self.query_one(EXISTS_BY_CODE_SQL[table], (code,))
        return row is not None

    def audit(
        self,
        actor: str,
        action: str,
        entity: str,
        entity_id: str,
        detail: Mapping[str, Any] | None = None,
        /,
        **extra: Any,
    ) -> None:
        """Record one mutation. Must run inside the mutation's transaction.

        Detail may be a mapping, keyword fields, or both (keywords win),
        so call sites state audit fields without dict punctuation.
        """
        self.conn.execute(
            "INSERT INTO audit_log(actor, action, entity, entity_id, detail, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (
                require_actor(actor),
                action,
                entity,
                entity_id,
                json.dumps({**(detail or {}), **extra}, sort_keys=True),
                format_datetime(utc_now()),
            ),
        )
        if self._depth > 0:
            self._pending_mutation_logs.append((action, entity, entity_id))
        else:
            log_mutation(action, entity, entity_id)

    def audit_action(
        self,
        actor: str,
        action: str,
        entity_id: str,
        detail: Mapping[str, Any] | None = None,
        /,
        **extra: Any,
    ) -> None:
        """Audit an action whose entity is its ``<entity>.<verb>`` prefix.

        Most mutations audit as e.g. ``alert.open`` on entity ``alert``;
        stating the entity again at every call site is pure repetition.
        Actions whose entity differs from the prefix (``allocation.award``
        on a proposal) keep using :meth:`audit` explicitly.
        """
        entity, separator, _verb = action.partition(".")
        if not separator or not entity:
            raise unusable("invalid_audit_action", f"audit action lacks entity prefix: {action!r}")
        self.audit(actor, action, entity, entity_id, detail, **extra)
