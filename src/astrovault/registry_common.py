"""Shared helpers for code-keyed registry entities.

List queries are set-based with nullable bound filter parameters and a
separate grouped count, so listing never loads a whole table into Python
and never issues a query per row.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.schema import CODE_TABLES
from astrovault.store import Row, Store
from astrovault.validation import (
    escape_like,
    format_datetime,
    require_actor,
    require_choice,
    require_code,
    require_int,
    utc_now,
)

# A guard re-reads related state inside the write transaction and raises a
# typed error to veto a status change (for example, live child records).
StatusGuard = Callable[[Store, Row, str], None]

MAX_PAGE_SIZE = 500


def now_text() -> str:
    return format_datetime(utc_now())


# Tables keyed by an integer id rather than a stable code.
_ID_TABLES = frozenset({"calibration_frames", "exposures"})


def fetch_by_id(store: Store, table: str, row_id: int, label: str) -> Row:
    """Fetch one id-keyed row from an allowlisted table or raise NotFound."""
    if table not in _ID_TABLES:
        raise ValidationError(f"cannot fetch from {table!r}", code="unknown_table")
    row = store.query_one(f"SELECT * FROM {table} WHERE id = ?", (row_id,))  # noqa: S608
    if row is None:
        raise NotFoundError(f"{label} not found: {row_id}", code=f"{label}_not_found")
    return row


def ensure_absent(store: Store, table: str, code: str, label: str) -> None:
    if store.exists(table, code):
        raise ConflictError(f"{label} already exists: {code}", code=f"{label}_exists")


def check_transition(
    current: str, target: str, transitions: dict[str, tuple[str, ...]], label: str
) -> None:
    if target == current:
        raise StateError(f"{label} is already {current}", code="already_in_state")
    if target not in transitions.get(current, ()):
        raise StateError(
            f"{label} cannot move from {current} to {target}", code="invalid_transition"
        )


def set_status(
    store: Store,
    *,
    actor: str,
    table: str,
    label: str,
    code: str,
    status: str,
    statuses: tuple[str, ...],
    transitions: dict[str, tuple[str, ...]],
    audit_action: str,
    guard: StatusGuard | None = None,
) -> Row:
    """Move one code-keyed record through its declared lifecycle.

    The single implementation behind every entity's status command: validate,
    re-read inside the write transaction, check the declared transition, run
    the optional cross-entity guard, update, and audit — atomically.
    """
    actor = require_actor(actor)
    code = require_code(code)
    status = require_choice(status, statuses, "status")
    with store.transaction():
        row = store.fetch(table, code, label)
        check_transition(str(row["status"]), status, transitions, label)
        if guard is not None:
            guard(store, row, status)
        store.conn.execute(
            f"UPDATE {table} SET status = ?, updated_at = ? WHERE code = ?",  # noqa: S608
            (status, now_text(), code),
        )
        store.audit(actor, audit_action, label, code, {"from": row["status"], "to": status})
        return store.fetch(table, code, label)


def page_bounds(limit: int, offset: int) -> tuple[int, int]:
    return (
        require_int(limit, "limit", minimum=1, maximum=MAX_PAGE_SIZE),
        require_int(offset, "offset", minimum=0, maximum=10_000_000),
    )


def list_rows(
    store: Store,
    table: str,
    *,
    status: str | None,
    search: str | None,
    search_columns: tuple[str, ...],
    limit: int,
    offset: int,
    equality: tuple[str, object] | None = None,
    filters: tuple[tuple[str, object], ...] = (),
) -> tuple[list[Row], int]:
    """Return one page plus the total matching count for an allowlisted table.

    ``equality``/``filters`` are typed ``(column, value)`` pairs: columns
    must be on the static allowlist and values are always bound, never
    interpolated. A ``None`` value means "no filter", matching the nullable
    status/search parameters. No caller can inject a raw SQL fragment.
    """
    if table not in CODE_TABLES:
        raise ValidationError(f"cannot list {table!r}", code="unknown_table")
    for column in search_columns:
        if column not in _SEARCH_COLUMNS:
            raise ValidationError(f"cannot search {column!r}", code="unknown_column")
    pairs = ((equality,) if equality is not None else ()) + filters
    for column, _value in pairs:
        if column not in _EQUALITY_COLUMNS:
            raise ValidationError(f"cannot filter by {column!r}", code="unknown_column")
    limit, offset = page_bounds(limit, offset)
    pattern = f"%{escape_like(search)}%" if search else None
    search_sql = " OR ".join(f"{column} LIKE :pattern ESCAPE '\\'" for column in search_columns)
    equality_sql = " ".join(
        f"AND (:eq{index} IS NULL OR {column} = :eq{index})"
        for index, (column, _value) in enumerate(pairs)
    )
    where = (
        f"WHERE (:status IS NULL OR status = :status) "
        f"AND (:pattern IS NULL OR ({search_sql})) {equality_sql}"
    )
    params: dict[str, object] = {"status": status, "pattern": pattern}
    params.update({f"eq{index}": value for index, (_column, value) in enumerate(pairs)})
    count = store.conn.execute(
        f"SELECT COUNT(*) AS n FROM {table} {where}",  # noqa: S608
        params,
    ).fetchone()
    rows = [
        dict(row)
        for row in store.conn.execute(
            f"SELECT * FROM {table} {where} ORDER BY code LIMIT :limit OFFSET :offset",  # noqa: S608
            {**params, "limit": limit, "offset": offset},
        ).fetchall()
    ]
    return rows, int(count["n"])


@dataclass(frozen=True)
class Page:
    """One list request: status/search filters plus validated paging."""

    status: str | None = None
    search: str | None = None
    limit: int = 100
    offset: int = 0


def list_entities(
    store: Store,
    table: str,
    *,
    statuses: tuple[str, ...],
    search_columns: tuple[str, ...],
    page: Page | None = None,
    equality: tuple[str, object] | None = None,
    filters: tuple[tuple[str, object], ...] = (),
) -> tuple[list[Row], int]:
    """Validate the status filter, then list: the shared list-endpoint shape."""
    page = page or Page()
    status = page.status
    if status is not None:
        status = require_choice(status, statuses, "status")
    return list_rows(
        store,
        table,
        status=status,
        search=page.search,
        search_columns=search_columns,
        limit=page.limit,
        offset=page.offset,
        equality=equality,
        filters=filters,
    )


_SEARCH_COLUMNS = frozenset(
    {
        "code",
        "name",
        "full_name",
        "email",
        "country",
        "detector",
        "title",
        "catalogue",
        "pipeline_name",
        "file_path",
    }
)
_EQUALITY_COLUMNS = frozenset(
    {
        "site_code",
        "telescope_code",
        "institution_code",
        "cycle_code",
        "pi_code",
        "object_type",
        "instrument_code",
        "kind",
        "product_type",
        "run_code",
        "medium",
    }
)
