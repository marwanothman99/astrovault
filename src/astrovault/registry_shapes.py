"""Declared registry shapes: getter, status setter, and lister factories.

Every code-keyed entity repeats three shapes verbatim — fetch by code,
lifecycle status change, paged list with declared filters. Entities declare table, label, and
vocabulary (plus guard/enrich hooks) once here; behaviour cannot drift
between entities because there is only one implementation, in
``registry_common``.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.errors import ConflictError, ValidationError
from astrovault.registry_common import Page, StatusGuard
from astrovault.schema import CODE_TABLES
from astrovault.store import Row, Store
from astrovault.validation import require_code

Getter = Callable[[Store, str], Row]
StatusSetter = Callable[..., Row]
Lister = Callable[..., tuple[list[Row], int]]
Enrich = Callable[[Row], Row]


def getter(table: str, label: str, enrich: Enrich | None = None) -> Getter:
    """Fetch one record by validated code, optionally enriched."""

    def get(store: Store, code: str) -> Row:
        row = store.fetch(table, require_code(code), label)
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
        row = rc.set_status(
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
# choice and None validates as a code. The keyword a caller passes is the
# column name, so CLI flags and domain filters cannot drift apart.
FilterSpec = tuple[str, tuple[str, ...] | None]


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

    Filters arrive under their column names (``site_code=...``); unknown
    filters are refused rather than silently ignored, choice filters are
    checked against their vocabulary, and code filters as codes. With
    ``parent=(filter_column, table, label)`` a given filter value must
    name an existing parent record (typed not-found), so listing children
    of a ghost parent is an error, not an empty page.
    """
    specs: tuple[FilterSpec, ...] = filters
    if equality_column is not None:
        specs = ((equality_column, None), *specs)

    def list_records(
        store: Store, page: Page | None = None, **given: object
    ) -> tuple[list[Row], int]:
        unknown = sorted(set(given) - {column for column, _vocab in specs})
        if unknown:
            raise ValidationError(
                f"unknown list filter(s): {', '.join(unknown)}", code="unknown_filter"
            )
        validated: list[tuple[str, object]] = []
        for column, vocabulary in specs:
            raw = given.get(column)
            if raw is not None and not isinstance(raw, str):
                raise ValidationError(f"{column} must be text", code="invalid_filter")
            value = (
                v.optional_choice(raw, vocabulary, column)
                if vocabulary is not None
                else v.optional_code(raw, column)
            )
            validated.append((column, value))
        if parent is not None:
            column, parent_table, parent_label = parent
            parent_value = dict(validated).get(column)
            if parent_value is not None:
                store.fetch(parent_table, str(parent_value), parent_label)
        rows, total = rc.list_entities(
            store,
            table,
            statuses=statuses,
            search_columns=search_columns,
            page=page,
            filters=tuple(validated),
        )
        return ([enrich(row) for row in rows] if enrich is not None else rows), total

    return list_records


def insert_audited(
    store: Store,
    table: str,
    label: str,
    values: Mapping[str, object],
    *,
    actor: str,
    detail: Mapping[str, object],
    enrich: Enrich | None = None,
) -> Row:
    """Insert one code-keyed record, audit ``<label>.create``, return it.

    The shared creator tail: callers validate and run cross-entity
    checks inside their transaction first, in their own order.
    """
    code = str(values["code"])
    rc.insert_row(store, table, values)
    store.audit(actor, f"{label}.create", label, code, detail)
    row = store.fetch(table, code, label)
    return enrich(row) if enrich is not None else row


def insert_with_unique_email(
    store: Store,
    table: str,
    label: str,
    values: Mapping[str, object],
    *,
    actor: str,
    detail: Mapping[str, object],
    enrich: Enrich | None = None,
) -> Row:
    """Insert a record whose email is unique in its table, audited.

    The pre-check names the holder; it cannot close the race with a
    concurrent writer, so the UNIQUE constraint remains the real arbiter
    and its violation maps to the same typed conflict. Investigators and
    staff members share this one implementation.
    """
    if table not in CODE_TABLES:
        raise ValidationError(f"cannot insert into {table!r}", code="unknown_table")
    email = str(values["email"])
    duplicate = store.query_one(f"SELECT code FROM {table} WHERE email = ?", (email,))  # noqa: S608
    if duplicate is not None:
        raise ConflictError(
            f"email {email} already belongs to {label} {duplicate['code']}", code="email_taken"
        )
    try:
        return insert_audited(
            store, table, label, values, actor=actor, detail=detail, enrich=enrich
        )
    except sqlite3.IntegrityError as exc:
        if "email" not in str(exc):
            raise
        raise ConflictError(
            f"email {email} already belongs to another {label}", code="email_taken"
        ) from exc
