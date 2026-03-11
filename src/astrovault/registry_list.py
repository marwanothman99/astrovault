"""Set-based list queries for registry entities.

Split from ``registry_common`` at the read seam. List queries are
set-based with nullable bound filter parameters and a separate
grouped count, so listing never loads a whole table into Python
and never issues a query per row. Spectroscopy registries reuse
these helpers rather than growing parallel list logic; when a
spectroscopy list behaved differently from every other list in
the system that would be a bug by definition, and sharing the
helper is how the definition stays true.

Listing is a read path with a contract
--------------------------------------
Every list endpoint answers the same shape -- a page of rows
and the total the page was drawn from -- with the same paging
bounds, the same refusal of unknown filters, and the same rule
that a named parent must exist. That uniformity is what lets
scripts page any entity with one code path, and what makes an
empty page mean "nothing matches" rather than "you misspelled
something". The total is computed with the same filters as the
page, in the same query family, so the two numbers cannot
disagree about what was asked.

Ordering is declared, never incidental
--------------------------------------
Each list states its ordering -- by code, by instant then id,
by name -- and the ordering is part of the endpoint's contract,
because paging an unordered query returns overlapping pages
that look like data corruption. Id breaks ties wherever the
natural key can repeat, so the order is total and stable across
calls even as rows are inserted between pages. Changing an
ordering is a visible declaration change, reviewed like one.

Filters validate against vocabularies
------------------------------------
An equality filter on a status or kind column validates its
value against the declared vocabulary before querying, so a
typo'd status is a typed refusal listing what was wrong, not
an empty page. Code filters validate as codes. Search text is
bound as a parameter with its wildcards escaped, so an operator
searching for a literal percent sign finds percent signs, not
everything.

Child lists and ghost parents
-----------------------------
Listing children of a named parent -- comparison stars of a
target, magnitudes of a standard, eclipses of a binary --
refuses a parent that does not exist. The refusal protects
against the most misleading empty page in the system: the one
that means "you typed the code wrong" but reads as "nothing
here". Unfiltered lists remain available for browsing, where
empty honestly means empty.

Totals match filters
--------------------
The total beside a page is counted with the identical filters,
so paging arithmetic a script performs -- pages remaining,
rows seen -- is exact. A total counted differently would make
every consumer's loop wrong in a way that looks like missing
data.
"""




from __future__ import annotations

import re
from dataclasses import dataclass

from astrovault import validation_text as vt
from astrovault.errors import refuse
from astrovault.registry_columns import _EQUALITY_COLUMNS, _SEARCH_COLUMNS
from astrovault.registry_tables import _CHILD_PARENTS, _INSERT_TABLES, MAX_PAGE_SIZE
from astrovault.schema import CODE_TABLES
from astrovault.store import Row, Store
from astrovault.validation_numbers import require_int


def page_bounds(limit: int, offset: int) -> tuple[int, int]:
    return (
        require_int(limit, "limit", minimum=1, maximum=MAX_PAGE_SIZE),
        require_int(offset, "offset", minimum=0, maximum=10_000_000),
    )


def equals_clauses(equals: dict[str, object]) -> tuple[str, dict[str, object]]:
    """Optional equality filters as a WHERE fragment plus bound params.

    Keys are column names, optionally table-qualified (``a.status``);
    the parameter name is the bare column. A ``None`` value matches
    every row. Column names are internal constants, checked as plain
    identifiers so they can never carry user input into the SQL text.
    """
    clauses = []
    bound: dict[str, object] = {}
    for column, value in equals.items():
        if not re.fullmatch(r"([a-z][a-z0-9_]*\.)?[a-z][a-z0-9_]*", column):
            raise refuse("unknown_column", f"cannot filter by {column!r}")
        param = column.rsplit(".", 1)[-1]
        clauses.append(f"(:{param} IS NULL OR {column} = :{param})")
        bound[param] = value
    return " AND ".join(clauses), bound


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
        raise refuse("unknown_table", f"cannot list {table!r}")
    for column in search_columns:
        if column not in _SEARCH_COLUMNS:
            raise refuse("unknown_column", f"cannot search {column!r}")
    pairs = ((equality,) if equality is not None else ()) + filters
    for column, _value in pairs:
        if column not in _EQUALITY_COLUMNS:
            raise refuse("unknown_column", f"cannot filter by {column!r}")
    limit, offset = page_bounds(limit, offset)
    pattern = f"%{vt.escape_like(search)}%" if search else None
    search_sql = " OR ".join(f"{column} LIKE :pattern ESCAPE '\\'" for column in search_columns)
    fragment, params = equals_clauses({"status": status, **dict(pairs)})
    where = f"WHERE {fragment} AND (:pattern IS NULL OR ({search_sql}))"
    params["pattern"] = pattern
    count = store.conn.execute(
        # Table in CODE_TABLES; filter/search columns in the
        # _EQUALITY_COLUMNS/_SEARCH_COLUMNS allowlists; values bound.
        f"SELECT COUNT(*) AS n FROM {table} {where}",  # noqa: S608 - CODE_TABLES/column allowlists
        params,
    ).fetchone()
    rows = [
        dict(row)
        for row in store.conn.execute(
            # Table in CODE_TABLES; filter/search columns in the
            # _EQUALITY_COLUMNS/_SEARCH_COLUMNS allowlists; values bound.
            f"SELECT * FROM {table} {where} ORDER BY code "  # noqa: S608 - CODE_TABLES/column allowlists
            "LIMIT :limit OFFSET :offset",
            {**params, "limit": limit, "offset": offset},
        ).fetchall()
    ]
    return rows, int(count["n"])


def paged_rows(
    store: Store,
    *,
    select: str,
    from_sql: str,
    where: str = "",
    params: dict[str, object] | None = None,
    equals: dict[str, object] | None = None,
    order_by: str,
    page: tuple[int, int],
) -> tuple[list[Row], int]:
    """One page plus total for a set-based list query.

    ``select``/``from_sql``/``where``/``order_by`` are static SQL fragments
    written by domain code (never user input); every value travels in the
    bound ``params``. ``equals`` declares optional equality filters (see
    :func:`equals_clauses`); ``where`` then carries only the extra
    clauses, joined with AND. This is the shared count-then-page shape
    behind the frame, exposure, and archive-search lists.
    """
    bound = dict(params or {})
    if equals:
        fragment, equals_params = equals_clauses(equals)
        bound = {**equals_params, **bound}
        where = "WHERE " + fragment + (f" AND {where}" if where else "")
    params = bound
    limit, offset = page_bounds(*page)
    count = store.conn.execute(f"SELECT COUNT(*) AS n {from_sql} {where}", params).fetchone()
    rows = [
        dict(row)
        for row in store.conn.execute(
            f"SELECT {select} {from_sql} {where} "
            f"ORDER BY {order_by} LIMIT :limit OFFSET :offset",
            {**params, "limit": limit, "offset": offset},
        ).fetchall()
    ]
    return rows, int(count["n"])


def paged_table(
    store: Store,
    table: str,
    *,
    where: str = "",
    params: dict[str, object] | None = None,
    equals: dict[str, object] | None = None,
    order_by: str,
    page: tuple[int, int] = (100, 0),
) -> tuple[list[Row], int]:
    """One page of whole rows from an allowlisted table (``SELECT *``).

    The common case of :func:`paged_rows` for single-table lists; joins and
    computed columns keep the general form. ``equals`` declares optional
    equality filters by column name: a ``None`` value matches every row,
    anything else must equal the column, always as a bound parameter.
    Column names are internal constants, checked as plain identifiers.
    """
    if table not in _INSERT_TABLES and table not in {"audit_log", "environmental_readings"}:
        raise refuse("unknown_table", f"cannot list {table!r}")
    return paged_rows(
        store,
        select="*",
        from_sql=f"FROM {table}",
        where=where,
        params=params,
        equals=equals,
        order_by=order_by,
        page=page,
    )


def list_child_rows(
    store: Store, table: str, parent_code: str, *, page: tuple[int, int] = (100, 0)
) -> tuple[list[Row], int]:
    """One page of rows belonging to a parent record, parent verified first.

    The shared shape behind reviews of a proposal and lines/payments of an
    invoice: the parent must exist (typed NotFound), then one set-based
    page ordered by the child's own id sequence.
    """
    parent = _CHILD_PARENTS.get(table)
    if parent is None:
        raise refuse("unknown_table", f"cannot list children from {table!r}")
    parent_table, parent_label, parent_column = parent
    parent_code = vt.require_code(parent_code, parent_column)
    store.fetch(parent_table, parent_code, parent_label)
    return paged_rows(
        store,
        select="*",
        from_sql=f"FROM {table}",
        where=f"WHERE {parent_column} = :parent",
        params={"parent": parent_code},
        order_by="id",
        page=page,
    )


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
        status = vt.require_choice(status, statuses, "status")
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
