"""Generic registry writes: insert, update, link, and fetch-by-id.

The registry helpers' write seam. Every helper here
writes through the allowlists in ``registry_tables`` with bound
values, stamps created/updated times in one place, and audits
through the store, so a domain creator states its values and its
audit words and nothing else. Id-keyed child rows share the
insert-audit-return tail in ``insert_audited_row``: the audit
entity is the action's prefix and its id the new row's.

Writes go through here or they explain themselves
-------------------------------------------------
The generic write helpers are the default path for inserting,
updating, and deleting registry rows: allowlisted tables,
identifier-checked columns, bound values, created/updated
stamps in one place, and an audit entry in the same transaction
as the write. A domain module that writes SQL by hand is making
a claim -- conditional updates, joins, set-based statements --
and the claim is visible in review precisely because the
default is so well-trodden. Hand-written writes still audit,
still bind values, and still refuse unknown tables; they differ
only in the statement shape.

Audit shape
-----------
Insert helpers audit with the action's prefix as the entity and
the new row's id or code as the subject, so the audit trail can
be filtered by subsystem without parsing prose. Update helpers
audit the changed field names, not the values: the trail says
what kind of change happened and who made it, while the values
themselves live in the row and, where history matters, in the
domain's own versioning. Delete helpers return the row as it
stood, so the caller reports exactly what was removed and the
audit detail can name its identifying fields after it is gone.

Transactions are the caller's
----------------------------
These helpers do not open transactions; the domain creator
does, so validation reads, duplicate checks, the write, and the
audit commit or roll back as one unit. A helper that opened its
own transaction would make that atomicity impossible to compose,
which is why the transaction boundary is always visible in the
domain function and never hidden in this layer.
Bound correction tails
----------------------
Entities that correct declared fields share one tail: update
the row, audit the sorted field names under the entity's update
action, and return the row fresh. Binding that tail to a table
and label once, beside the entity's other declared shapes,
means a correction function states only its validation and its
changes. The audit wording cannot drift between entities
because there is one place that writes it, and a reviewer
checking that corrections audit honestly reads that one place
rather than nineteen near-identical call sites.

Why shapes are declared, not inherited
--------------------------------------
An entity declares its table, label, vocabulary, and hooks in
one place and receives its getter, lister, and status setter
from the factories here. Inheritance would state the same
facts spread across a class hierarchy, where a reviewer must
assemble the entity from its ancestors before judging it. A
declaration can be read in one screen: this table, this label,
these statuses, this guard. When an entity genuinely does not
fit a shape -- a getter that scores against a parent record, a
lister that joins -- it writes that function by hand beside
the declaration, and the exception is visible exactly where
the shape would otherwise have been. The factories stay small
because they refuse to grow options for every exception; an
option nobody else uses is a hand-written function wearing a
factory's clothes.


"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from astrovault import validation_text as vt
from astrovault.errors import conflict, missing, refuse
from astrovault.registry_tables import _COLUMN_RE, _ID_TABLES, _INSERT_TABLES, _UPDATE_KEYS
from astrovault.sql_literals import DELETE_BY_ID_SQL, FETCH_BY_ID_SQL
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


def field_updater(table: str, label: str) -> Callable[..., Row]:
    """Correction tail bound to one entity: update, audit, return fresh.

    The update-side twin of :func:`inserter`: modules declare
    ``_update = field_updater(table, label)`` beside their other
    shapes, so a correction states only its changes while the audit
    action ``<label>.update`` and the sorted field detail are stated
    once, here, for every entity.
    """

    def update(store: Store, actor: str, code: str, changes: Mapping[str, object]) -> Row:
        return apply_update(
            store,
            actor,
            code,
            changes,
            f"{label}.update",
            {"fields": sorted(changes)},
            table=table,
            label=label,
        )

    return update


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


def apply_id_update(
    store: Store,
    actor: str,
    row_id: int,
    changes: Mapping[str, object],
    action: str,
    *,
    table: str,
    label: str,
) -> Row:
    """Update one id-keyed row, audit the changed fields, return it fresh.

    The id-keyed twin of :func:`apply_update`: the caller validated
    the changes and opened the transaction; existence is checked
    here so a missing id is the typed not-found, never a silent
    zero-row update.
    """
    fetch_by_id(store, table, row_id, label)
    update_row(store, table, row_id, changes)
    store.audit_action(actor, action, str(row_id), fields=sorted(changes))
    return fetch_by_id(store, table, row_id, label)


def delete_id_row(
    store: Store,
    actor: str,
    row_id: int,
    *,
    table: str,
    label: str,
    action: str,
    detail: Mapping[str, object],
) -> Row:
    """Delete one id-keyed row, audit it with caller detail, return it.

    Only tables with a literal delete statement may be removed
    this way; the returned row is the record as it stood, so the
    caller can enrich and report exactly what was removed.
    """
    row = fetch_by_id(store, table, row_id, label)
    store.conn.execute(DELETE_BY_ID_SQL[table], (row_id,))
    store.audit_action(actor, action, str(row_id), **detail)
    return row


def apply_notes_update(
    store: Store,
    actor: str,
    row_id: int,
    changes: dict[str, object],
    notes: str | None,
    *,
    table: str,
    label: str,
    action: str,
    enrich: Callable[[Row], Row],
) -> Row:
    """Fold notes in, refuse an empty update, apply and enrich it.

    The shared tail of id-keyed correction endpoints (comparison
    stars, catalogue magnitudes, photometry points): the caller
    validated its own fields into ``changes``; everything after
    that -- notes, the no-changes refusal, the transaction, the
    audit, the enrichment -- is identical and lives here.
    """
    add_notes_change(changes, notes)
    require_changes(changes)
    with store.transaction():
        return enrich(
            apply_id_update(store, actor, row_id, changes, action, table=table, label=label)
        )
