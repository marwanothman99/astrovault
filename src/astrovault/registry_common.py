"""Shared helpers for code-keyed registry entities.

List queries are set-based with nullable bound filter parameters and a
separate grouped count, so listing never loads a whole table into Python
and never issues a query per row.
"""

from __future__ import annotations

from astrovault.errors import ConflictError, StateError, ValidationError
from astrovault.store import Row, Store
from astrovault.validation import escape_like, format_datetime, require_int, utc_now

MAX_PAGE_SIZE = 500


def now_text() -> str:
    return format_datetime(utc_now())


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
    extra_where: str = "",
    extra_params: tuple[object, ...] = (),
) -> tuple[list[Row], int]:
    """Return one page plus the total matching count for an allowlisted table."""
    if table not in _LIST_TABLES:
        raise ValidationError(f"cannot list {table!r}", code="unknown_table")
    for column in search_columns:
        if column not in _SEARCH_COLUMNS:
            raise ValidationError(f"cannot search {column!r}", code="unknown_column")
    limit, offset = page_bounds(limit, offset)
    pattern = f"%{escape_like(search)}%" if search else None
    search_sql = " OR ".join(
        f"{column} LIKE :pattern ESCAPE '\\'" for column in search_columns
    )
    where = (
        f"WHERE (:status IS NULL OR status = :status) "
        f"AND (:pattern IS NULL OR ({search_sql})) {extra_where}"
    )
    params: dict[str, object] = {"status": status, "pattern": pattern}
    for index, value in enumerate(extra_params):
        params[f"extra{index}"] = value
    total_row = store.query_one(
        f"SELECT COUNT(*) AS n FROM {table} {where}",  # noqa: S608
        tuple(params.values()),
    )
    # sqlite3 binds named placeholders from a mapping; keep one code path.
    rows = [
        dict(row)
        for row in store.conn.execute(
            f"SELECT * FROM {table} {where} ORDER BY code LIMIT :limit OFFSET :offset",  # noqa: S608
            {**params, "limit": limit, "offset": offset},
        ).fetchall()
    ]
    total = int(total_row["n"]) if total_row else 0
    return rows, total


_LIST_TABLES = frozenset(
    {"sites", "telescopes", "instruments", "institutions", "investigators"}
)
_SEARCH_COLUMNS = frozenset({"code", "name", "full_name", "email", "country", "detector"})


def register_list_table(table: str) -> None:
    global _LIST_TABLES
    _LIST_TABLES = _LIST_TABLES | {table}
