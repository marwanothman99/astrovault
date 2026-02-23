"""Generic registry writes: insert, update, link, and fetch-by-id.

Split from ``registry_common`` at the write seam. Every helper here
writes through the allowlists in ``registry_tables`` with bound
values, stamps created/updated times in one place, and audits
through the store, so a domain creator states its values and its
audit words and nothing else. Id-keyed child rows share the
insert-audit-return tail in ``insert_audited_row``: the audit
entity is the action's prefix and its id the new row's.
"""

from __future__ import annotations

from collections.abc import Mapping

from astrovault import validation_text as vt
from astrovault.errors import conflict, missing, refuse
from astrovault.registry_tables import _COLUMN_RE, _ID_TABLES, _INSERT_TABLES, _UPDATE_KEYS
from astrovault.sql_literals import FETCH_BY_ID_SQL
from astrovault.store import Row, Store
from astrovault.validation_dates import format_datetime, utc_now


def now_text() -> str:
    return format_datetime(utc_now())


def coded_values(code: str, status: str = "active", **fields: object) -> dict[str, object]:
    """Creator values for a code-keyed record in its initial status.

    Most entities start ``active``; those with another initial status
    (draft grants and agreements, pending milestones, …) pass
    ``status=`` among the fields.
    """
    return {"code": code, "status": status, **fields}


def fetch_by_id(store: Store, table: str, row_id: int, label: str) -> Row:
    """Fetch one id-keyed row from an allowlisted table or raise NotFound."""
    if table not in _ID_TABLES:
        raise refuse("unknown_table", f"cannot fetch from {table!r}")
    row = store.query_one(FETCH_BY_ID_SQL[table], (row_id,))
    if row is None:
        raise missing(f"{label}_not_found", f"{label} not found: {row_id}")
    return row


def insert_row(
    store: Store,
    table: str,
    values: Mapping[str, object],
    *,
    stamp_created: bool = True,
    stamp_updated: bool = True,
) -> int:
    """Insert one row from a column mapping; returns the rowid.

    Table must be allowlisted and column names must be plain identifiers
    written by domain code (never user input); every value is bound.
    ``created_at``/``updated_at`` are stamped here unless supplied (or
    the table has no such column, as ``release_items``), so
    creators do not each restate the timestamp plumbing.
    """
    if table not in _INSERT_TABLES:
        raise refuse("unknown_table", f"cannot insert into {table!r}")
    row = dict(values)
    stamp = now_text()
    if stamp_created:
        row.setdefault("created_at", stamp)
    if stamp_updated:
        row.setdefault("updated_at", stamp)
    columns = list(row)
    for column in columns:
        if not _COLUMN_RE.match(column):
            raise refuse("unknown_column", f"cannot insert column {column!r}")
    placeholders = ", ".join("?" for _ in columns)
    cursor = store.conn.execute(
        # Table in _INSERT_TABLES, columns plain identifiers from
        # domain code (_COLUMN_RE); every value is bound.
        f"INSERT INTO {table}({', '.join(columns)}) VALUES ({placeholders})",  # noqa: S608 - _INSERT_TABLES/_COLUMN_RE allowlists
        tuple(row[column] for column in columns),
    )
    return int(cursor.lastrowid or 0)


def insert_audited_row(
    store: Store,
    table: str,
    values: Mapping[str, object],
    actor: str,
    action: str,
    detail: Mapping[str, object] | None = None,
    /,
    **extra: object,
) -> Row:
    """Insert one id-keyed child row, audit it, return it fresh.

    The shared tail behind facility readings, mirror cleanings,
    image-quality readings, and throughput measurements: the audit
    entity is the action's prefix and its id the new row's, so callers
    state only the table, values, and audit detail. Callers run their
    checks (and any sibling writes) inside their transaction first;
    nested calls join it.

    Audit detail keywords ride beside the row exactly as the caller
    states them, so the audit trail keeps the domain's own words
    (mirror, method, gain) rather than a generic column dump. The
    returned row is re-read after the insert, so defaults and
    stamps the database applied are what the caller reports.
    """
    row_id = insert_row(store, table, values)
    store.audit_action(actor, action, str(row_id), detail, **extra)
    row = store.query_one(FETCH_BY_ID_SQL[table], (row_id,))
    assert row is not None  # noqa: S101 - just inserted in this transaction
    return row


def update_row(
    store: Store,
    table: str,
    key_value: object,
    values: Mapping[str, object] | None = None,
    /,
    **fields: object,
) -> None:
    """Update one row by its key, stamping ``updated_at``.

    The write-side twin of :func:`insert_row`: allowlisted table and plain
    identifier columns written by domain code, every value bound. Columns
    may be stated as keywords (the usual shape) or as one mapping built
    earlier; keywords win. Callers with conditional SQL (CASE/COALESCE)
    keep their hand-written UPDATE.
    """
    key_column = _UPDATE_KEYS.get(table)
    if key_column is None:
        raise refuse("unknown_table", f"cannot update {table!r}")
    row = {**(values or {}), **fields}
    row.setdefault("updated_at", now_text())
    for column in row:
        if not _COLUMN_RE.match(column):
            raise refuse("unknown_column", f"cannot update column {column!r}")
    assignments = ", ".join(f"{column} = ?" for column in row)
    store.conn.execute(
        # Table/key in _UPDATE_KEYS, columns plain identifiers from
        # domain code (_COLUMN_RE); every value is bound.
        f"UPDATE {table} SET {assignments} WHERE {key_column} = ?",  # noqa: S608 - _UPDATE_KEYS/_COLUMN_RE allowlists
        (*row.values(), key_value),
    )


def apply_update(
    store: Store,
    actor: str,
    code: str,
    values: Mapping[str, object],
    action: str,
    detail: Mapping[str, object],
    *,
    table: str,
    label: str,
) -> Row:
    """Update one code-keyed row, audit the change, return it fresh.

    The shared transition tail behind milestone, follow-up, job,
    expenditure, and in-kind lifecycle writes; callers run their
    checks inside their transaction first and enrich the result.
    """
    update_row(store, table, code, values)
    store.audit_action(actor, action, code, detail)
    return store.fetch(table, code, label)


def require_changes(changes: Mapping[str, object]) -> None:
    """Refuse an update that changes nothing, with the shared code."""
    if not changes:
        raise refuse("no_changes", "nothing to update")


def add_notes_change(changes: dict[str, object], notes: str | None) -> None:
    """Fold an optional notes correction into an update's changes."""
    if notes is not None:
        changes["notes"] = vt.optional_text(notes, "notes")


def insert_link_row(store: Store, table: str, actor: str, **pair: object) -> None:
    """Insert one many-to-many link row stamped with who added it.

    Link tables (release items, publication links) carry ``added_by``
    and ``added_at`` instead of the created/updated tail; stating the
    stamp shape once keeps every link writer identical.
    """
    insert_row(
        store,
        table,
        {**pair, "added_by": actor, "added_at": now_text()},
        stamp_created=False,
        stamp_updated=False,
    )


def ensure_absent(store: Store, table: str, code: str, label: str) -> None:
    if store.exists(table, code):
        raise conflict(f"{label}_exists", f"{label} already exists: {code}")
