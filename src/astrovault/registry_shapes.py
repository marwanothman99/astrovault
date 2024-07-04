"""Declared registry shapes: getter, status setter, and lister factories.

Every code-keyed entity repeats three shapes verbatim — fetch by code,
lifecycle status change, paged list. Entities declare table, label, and
vocabulary (plus guard/enrich hooks) once here; behaviour cannot drift
between entities because there is only one implementation, in
``registry_common``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from astrovault import registry_common as rc
from astrovault.errors import ValidationError
from astrovault.registry_common import Page, StatusGuard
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


def lister(
    table: str,
    statuses: tuple[str, ...],
    search_columns: tuple[str, ...],
    *,
    equality_column: str | None = None,
) -> Lister:
    """Paged list with an optional single equality filter.

    The filter arrives under its column name (``site_code=...``), the
    same keyword the explicit wrappers used; unknown filters are refused
    rather than silently ignored.
    """

    def list_records(
        store: Store, page: Page | None = None, **filters: object
    ) -> tuple[list[Row], int]:
        if equality_column is None:
            if filters:
                raise ValidationError(
                    f"unknown list filter(s): {', '.join(sorted(filters))}",
                    code="unknown_filter",
                )
            equality = None
        else:
            value = filters.pop(equality_column, None)
            if filters:
                raise ValidationError(
                    f"unknown list filter(s): {', '.join(sorted(filters))}",
                    code="unknown_filter",
                )
            equality = (equality_column, value)
        return rc.list_entities(
            store,
            table,
            statuses=statuses,
            search_columns=search_columns,
            page=page,
            equality=equality,
        )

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
