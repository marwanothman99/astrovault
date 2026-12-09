"""Declared registry shapes: getter, status setter, and lister factories.

Every code-keyed entity repeats three shapes verbatim — fetch by code,
lifecycle status change, paged list with declared filters. Entities
declare table, label, and vocabulary (plus guard/enrich hooks) once
through :func:`entity_shapes`/:func:`read_shapes`; behaviour cannot
drift between entities because there is only one implementation, in
the registry seam modules.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping
from typing import Any

from astrovault import validation_text as vt
from astrovault.errors import conflict, refuse
from astrovault.registry_list import Page, list_entities, paged_rows, paged_table
from astrovault.registry_status import StatusGuard, set_status
from astrovault.registry_write import apply_update, ensure_absent, insert_row
from astrovault.schema import CODE_TABLES
from astrovault.store import Row, Store
from astrovault.validation_dates import optional_date
from astrovault.validation_numbers import optional_id, optional_int

Getter = Callable[[Store, str], Row]
StatusSetter = Callable[..., Row]
Lister = Callable[..., tuple[list[Row], int]]
Enrich = Callable[[Row], Row]
EnrichGiven = Callable[[Row, Mapping[str, object]], Row]


def getter(table: str, label: str, enrich: Enrich | None = None) -> Getter:
    """Fetch one record by validated code, optionally enriched."""

    def get(store: Store, code: str) -> Row:
        row = store.fetch(table, vt.require_code(code), label)
        return enrich(row) if enrich is not None else row

    return get


def status_setter(
    table: str,
    label: str,
    statuses: tuple[str, ...],
    transitions: dict[str, tuple[str, ...]],
    *,
    guard: StatusGuard | None = None,
    enrich: Enrich | None = None,
) -> StatusSetter:
    """Lifecycle setter auditing as ``<label>.status``."""

    def set_status_for(store: Store, *, actor: str, code: str, status: str) -> Row:
        row = set_status(
            store,
            actor=actor,
            table=table,
            label=label,
            code=code,
            status=status,
            statuses=statuses,
            transitions=transitions,
            audit_action=f"{label}.status",
            guard=guard,
        )
        return enrich(row) if enrich is not None else row

    return set_status_for


# One list filter: (column, vocabulary) where a vocabulary validates as a
# choice, "text"/"email" validate as those shapes, and None validates as
# a code. The keyword a caller passes is the column name, so CLI flags
# and domain filters cannot drift apart.
FilterVocab = tuple[str, ...] | str | None
FilterSpec = tuple[str, FilterVocab]
# A joined-list filter: caller keyword -> (SQL column, vocabulary), where
# the vocabulary may also be "date" or "int" for those filter shapes.
QueryFilters = Mapping[str, tuple[str, FilterVocab]]
# Extra clauses for a joined list: given all caller keywords, return the
# static WHERE fragment, its bound params, and the keywords it consumed.
QueryExtra = Callable[
    [Mapping[str, object]],
    tuple[str, dict[str, object], frozenset[str], dict[str, object]],
]


def _validated_filters(
    specs: tuple[FilterSpec, ...], given: Mapping[str, object]
) -> dict[str, object]:
    """Validate declared list filters; unknown filters are refused."""
    unknown = sorted(set(given) - {column for column, _vocab in specs})
    if unknown:
        raise refuse("unknown_filter", f"unknown list filter(s): {', '.join(unknown)}")
    return {column: _validated_value(column, given.get(column), vocab) for column, vocab in specs}


def _validated_value(column: str, raw: object, vocabulary: FilterVocab) -> object:
    """Validate one declared list-filter value against its vocabulary."""
    if vocabulary == "int":
        return optional_id(raw, column)  # type: ignore[arg-type]
    if vocabulary == "flag":
        return optional_int(raw, column, minimum=0, maximum=1)  # type: ignore[arg-type]
    if raw is not None and not isinstance(raw, str):
        raise refuse("invalid_filter", f"{column} must be text")
    if isinstance(vocabulary, str) and vocabulary.startswith("text"):
        limit = int(vocabulary[4:]) if vocabulary[4:].isdigit() else 200
        return vt.require_text(raw, column, max_length=limit) if raw else None
    if vocabulary == "email":
        return vt.require_email(raw, column).lower() if raw else None
    if vocabulary == "date":
        return optional_date(raw, column)
    if vocabulary is not None:
        return vt.optional_choice(raw, vocabulary, column)  # type: ignore[arg-type]
    return vt.optional_code(raw, column)


def lister(
    table: str,
    statuses: tuple[str, ...],
    search_columns: tuple[str, ...],
    *,
    equality_column: str | None = None,
    filters: tuple[FilterSpec, ...] = (),
    enrich: Enrich | None = None,
    parent: tuple[str, str, str] | None = None,
) -> Lister:
    """Paged list with declared, validated equality filters.

    Unknown filters are refused, choice filters checked against
    their vocabulary, code filters as codes. With ``parent`` a
    given filter value must name an existing parent record, so
    listing children of a ghost parent is an error, not an
    empty page.
    """
    specs: tuple[FilterSpec, ...] = filters
    if equality_column is not None:
        specs = ((equality_column, None), *specs)

    def list_records(
        store: Store, page: Page | None = None, **given: object
    ) -> tuple[list[Row], int]:
        validated = list(_validated_filters(specs, given).items())
        if parent is not None:
            column, parent_table, parent_label = parent
            parent_value = dict(validated).get(column)
            if parent_value is not None:
                store.fetch(parent_table, str(parent_value), parent_label)
        rows, total = list_entities(
            store,
            table,
            statuses=statuses,
            search_columns=search_columns,
            page=page,
            filters=tuple(validated),
        )
        return ([enrich(row) for row in rows] if enrich is not None else rows), total

    return list_records


def read_shapes(
    table: str,
    label: str,
    statuses: tuple[str, ...],
    search_columns: tuple[str, ...],
    *,
    enrich: Enrich | None = None,
    **list_options: Any,
) -> tuple[Getter, Lister]:
    """Getter + lister for one entity, declaring its identity once.

    ``list_options`` are :func:`lister` options (``filters``,
    ``equality_column``, ``parent``) forwarded unchanged.
    """
    return getter(table, label, enrich), lister(
        table, statuses, search_columns, enrich=enrich, **list_options
    )


def entity_shapes(
    table: str,
    label: str,
    statuses: tuple[str, ...],
    transitions: dict[str, tuple[str, ...]],
    search_columns: tuple[str, ...],
    *,
    enrich: Enrich | None = None,
    guard: StatusGuard | None = None,
    **list_options: Any,
) -> tuple[Getter, Lister, StatusSetter]:
    """Getter + lister + status setter for one lifecycle entity."""
    get_record, list_records = read_shapes(
        table, label, statuses, search_columns, enrich=enrich, **list_options
    )
    setter = status_setter(table, label, statuses, transitions, guard=guard, enrich=enrich)
    return get_record, list_records, setter


def insert_audited(
    store: Store,
    table: str,
    label: str,
    values: Mapping[str, object],
    actor: str,
    detail: Mapping[str, object] | None = None,
    *,
    enrich: Enrich | None = None,
    unique_email: bool = False,
    **extra: object,
) -> Row:
    """Insert one code-keyed record, audit ``<label>.create``, return it.

    Callers validate and run cross-entity checks inside their
    transaction first; the code's absence is ensured here inside
    the write transaction. With ``unique_email`` the pre-check
    names the holder and the UNIQUE constraint arbitrates under
    a concurrent writer, mapping to the same typed conflict.
    """
    with store.transaction():
        if unique_email and table not in CODE_TABLES:
            raise refuse("unknown_table", f"cannot insert into {table!r}")
        ensure_absent(store, table, str(values["code"]), label)
        email = str(values["email"]) if unique_email else None
        if email is not None:
            # Closed mapping: the two unique-email tables, literal SQL.
            email_queries = {
                "investigators": "SELECT code FROM investigators WHERE email = ?",
                "staff_members": "SELECT code FROM staff_members WHERE email = ?",
            }
            duplicate = store.query_one(email_queries[table], (email,))
            if duplicate is not None:
                raise conflict(
                    "email_taken", f"email {email} already belongs to {label} {duplicate['code']}"
                )
        code = str(values["code"])
        try:
            insert_row(store, table, values)
        except sqlite3.IntegrityError as exc:
            if email is None or "email" not in str(exc):
                raise
            raise conflict(
                "email_taken", f"email {email} already belongs to another {label}"
            ) from exc
        store.audit_action(actor, f"{label}.create", code, {**(detail or {}), **extra})
        row = store.fetch(table, code, label)
        return enrich(row) if enrich is not None else row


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


Inserter = Callable[..., Row]


def inserter(
    table: str,
    label: str,
    *,
    enrich: Enrich | None = None,
    unique_email: bool = False,
) -> Inserter:
    """Creator tail bound to one entity: insert, audit, return enriched.

    Modules declare ``_insert = inserter(table, label, ...)`` beside
    their other shapes, so creator bodies state only values and audit
    detail instead of restating table/label/enrich on every call.
    """

    def insert(
        store: Store,
        values: Mapping[str, object],
        actor: str,
        detail: Mapping[str, object] | None = None,
        **extra: object,
    ) -> Row:
        return insert_audited(
            store,
            table,
            label,
            values,
            actor,
            detail,
            enrich=enrich,
            unique_email=unique_email,
            **extra,
        )

    return insert


def child_lister(
    table: str,
    order_by: str,
    filters: tuple[FilterSpec, ...],
    *,
    parent: tuple[str, str, str] | None = None,
    enrich: Enrich | None = None,
) -> Lister:
    """Paged list of an id-keyed child table with declared filters.

    The id-keyed twin of :func:`lister`, with the same filter
    validation and parent-existence rule.
    """

    def list_children(
        store: Store, limit: int = 100, offset: int = 0, **given: object
    ) -> tuple[list[Row], int]:
        equals = _validated_filters(filters, given)
        if parent is not None:
            column, parent_table, parent_label = parent
            if equals.get(column) is not None:
                store.fetch(parent_table, str(equals[column]), parent_label)
        rows, total = paged_table(
            store, table, equals=equals, order_by=order_by, page=(limit, offset)
        )
        return ([enrich(row) for row in rows] if enrich is not None else rows), total

    return list_children


def query_lister(
    select: str,
    from_sql: str,
    order_by: str,
    filters: QueryFilters,
    *,
    parent: tuple[str, str, str] | None = None,
    enrich: Enrich | None = None,
    extra: QueryExtra | None = None,
    enrich_given: EnrichGiven | None = None,
) -> Lister:
    """Paged list over a join/computed select with declared filters.

    Caller keywords map to SQL columns and validate as child
    filters do; ``extra`` adds static WHERE clauses and
    ``parent`` requires a given parent filter to exist.
    """

    def list_query(
        store: Store,
        limit: int = 100,
        offset: int = 0,
        page: Page | None = None,
        **given: object,
    ) -> tuple[list[Row], int]:
        if page is not None:
            limit, offset = page.limit, page.offset
            given.setdefault("status", page.status)
            given.setdefault("search", page.search)
        where, params, consumed, overrides = (
            extra(given) if extra is not None else ("", {}, frozenset(), {})
        )
        unknown = sorted(set(given) - consumed - set(filters))
        if unknown:
            raise refuse("unknown_filter", f"unknown list filter(s): {', '.join(unknown)}")
        equals = {
            column: _validated_value(name, given.get(name), vocabulary)
            for name, (column, vocabulary) in filters.items()
        }
        equals.update(overrides)
        if parent is not None:
            keyword, parent_table, parent_label = parent
            if equals.get(filters[keyword][0]) is not None:
                store.fetch(parent_table, str(equals[filters[keyword][0]]), parent_label)
        rows, total = paged_rows(
            store,
            select=select,
            from_sql=from_sql,
            equals=equals,
            where=where,
            params=params,
            order_by=order_by,
            page=(limit, offset),
        )
        if enrich_given is not None:
            rows = [enrich_given(row, given) for row in rows]
        elif enrich is not None:
            rows = [enrich(row) for row in rows]
        return rows, total

    return list_query


def like_extra(*columns: str) -> QueryExtra:
    """Substring-search extra over static columns (``search`` keyword).

    The pattern is escaped for LIKE, so a literal ``%`` or ``_`` in an
    operator's query matches itself, never a wildcard.
    """
    clauses = " OR ".join(f"{column} LIKE :pattern ESCAPE '\\'" for column in columns)

    def extra(
        given: Mapping[str, object],
    ) -> tuple[str, dict[str, object], frozenset[str], dict[str, object]]:
        search = given.get("search")
        pattern = f"%{vt.escape_like(str(search))}%" if search else None
        return f"(:pattern IS NULL OR {clauses})", {"pattern": pattern}, frozenset({"search"}), {}

    return extra
