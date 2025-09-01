"""ADQL compilation and read-only execution over the VO catalogue.

The compiler walks the parser's AST and emits one parameterised SQL
statement: table and column identifiers come only from the declared
catalogue spec (``vocab_vo``), every literal value is a bound ``?``
parameter, and the table's access predicate is always ANDed in, so
embargoed or unpublished rows cannot be reached by any query shape.
Literal types are checked against column datatypes at compile time
(a string compared to a numeric column is a typed refusal, not a
silent SQLite affinity conversion).

``CONTAINS`` compiles to an exact haversine separation in SQL,
which needs SQLite's math functions; their absence is a typed
environment error, probed before execution. Execution runs under
``PRAGMA query_only`` and fetches one row past the effective cap so
truncation is detected and reported, never silent. Ordering is
deterministic: the declared ORDER BY, then the table's first column
as tie-break (or alone when no ORDER BY is given).
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass

from astrovault.errors import refuse, unusable
from astrovault.store import Row, Store
from astrovault.validation_numbers import require_int
from astrovault.vo_adql import (
    And,
    Between,
    ColumnRef,
    Compare,
    Contains,
    Expr,
    InList,
    IsNull,
    Like,
    Literal,
    Not,
    Operand,
    Or,
    Query,
    parse_error,
    unsupported,
)
from astrovault.vo_adql_parse import parse_adql
from astrovault.vo_catalogue import ColumnSpec, TableSpec, get_table, resolve_as_of
from astrovault.vocab_vo import VO_DEFAULT_MAX_ROWS, VO_MAX_ROWS

# Boundary tolerance for cone predicates, in degrees: a target whose
# computed separation is within this of the radius counts as inside,
# so exact-boundary placements survive floating-point rounding.
SEPARATION_EPSILON_DEG = 1e-9


@dataclass(frozen=True)
class CompiledQuery:
    spec: TableSpec
    columns: tuple[ColumnSpec, ...]
    sql: str
    params: tuple[object, ...]
    limit: int | None
    max_rows: int
    as_of: str

    @property
    def effective_cap(self) -> int:
        return min(self.limit, self.max_rows) if self.limit is not None else self.max_rows

    @property
    def cap_binds(self) -> bool:
        """True when the row cap, not the query's LIMIT, bounds the result."""
        return self.limit is None or self.limit > self.max_rows


class _Compiler:
    def __init__(self, spec: TableSpec) -> None:
        self._spec = spec
        self._params: list[object] = []

    def column(self, ref: ColumnRef) -> ColumnSpec:
        if ref.qualifier is not None and ref.qualifier.lower() != self._spec.name:
            raise parse_error(
                f"qualifier {ref.qualifier!r} does not name table {self._spec.name}",
                ref.position,
            )
        spec = self._spec.column(ref.name.lower())
        if spec is None:
            raise refuse(
                "unknown_vo_column",
                f"table {self._spec.name} has no column {ref.name!r}; "
                f"columns: {', '.join(self._spec.column_names())}",
            )
        return spec

    def _bind(self, literal: Literal, column: ColumnSpec) -> str:
        value = literal.value
        if column.datatype == "char" and not isinstance(value, str):
            raise parse_error(
                f"column {column.name} is text; compare it with a string literal",
                literal.position,
            )
        if column.datatype != "char" and isinstance(value, str):
            raise parse_error(
                f"column {column.name} is numeric; compare it with a number",
                literal.position,
            )
        self._params.append(value)
        return "?"

    def _operand(self, operand: Operand, other: ColumnSpec | None) -> tuple[str, ColumnSpec | None]:
        if isinstance(operand, ColumnRef):
            spec = self.column(operand)
            return f't."{spec.name}"', spec
        if other is None:
            raise parse_error("a comparison needs at least one column", operand.position)
        return self._bind(operand, other), None

    def expr(self, expr: Expr) -> str:
        if isinstance(expr, And):
            return f"({self.expr(expr.left)} AND {self.expr(expr.right)})"
        if isinstance(expr, Or):
            return f"({self.expr(expr.left)} OR {self.expr(expr.right)})"
        if isinstance(expr, Not):
            return f"(NOT {self.expr(expr.expr)})"
        if isinstance(expr, Compare):
            return self._compare(expr)
        if isinstance(expr, InList):
            column = self.column(expr.column)
            marks = ", ".join(self._bind(value, column) for value in expr.values)
            negated = "NOT " if expr.negated else ""
            return f't."{column.name}" {negated}IN ({marks})'
        if isinstance(expr, Like):
            column = self.column(expr.column)
            if column.datatype != "char":
                raise parse_error(
                    f"LIKE needs a text column, not {column.name}", expr.pattern.position
                )
            negated = "NOT " if expr.negated else ""
            return (
                f"t.\"{column.name}\" {negated}LIKE {self._bind(expr.pattern, column)} ESCAPE '\\'"
            )
        if isinstance(expr, Between):
            column = self.column(expr.column)
            low = self._bind(expr.low, column)
            high = self._bind(expr.high, column)
            negated = "NOT " if expr.negated else ""
            return f't."{column.name}" {negated}BETWEEN {low} AND {high}'
        if isinstance(expr, IsNull):
            column = self.column(expr.column)
            return f't."{column.name}" IS {"NOT " if expr.negated else ""}NULL'
        return self._contains(expr)

    def _compare(self, expr: Compare) -> str:
        left_sql, left_column = (
            self._operand(expr.left, None) if isinstance(expr.left, ColumnRef) else (None, None)
        )
        right_sql, right_column = self._operand(expr.right, left_column)
        if left_sql is None:
            assert right_column is not None  # noqa: S101 - parser bars literal/literal
            left_sql, _ = self._operand(expr.left, right_column)
        elif right_column is not None:
            assert left_column is not None  # noqa: S101 - left_sql came from a column
            if (left_column.datatype == "char") != (right_column.datatype == "char"):
                raise parse_error("compared columns have incompatible types", expr.right.position)
        op = "<>" if expr.op == "!=" else expr.op
        return f"{left_sql} {op} {right_sql}"

    def _contains(self, expr: Contains) -> str:
        ra = self.column(expr.ra_column)
        dec = self.column(expr.dec_column)
        if self._spec.name != "targets" or (ra.name, dec.name) != ("ra_deg", "dec_deg"):
            raise unsupported(
                "CONTAINS over tables without ra_deg/dec_deg positions (targets only)",
                expr.position,
            )
        # Haversine separation, stable at small angles; all values bound.
        self._params.extend(
            (expr.dec_deg, expr.dec_deg, expr.ra_deg, expr.radius_deg + SEPARATION_EPSILON_DEG)
        )
        inside = (
            "(2 * asin(min(1.0, sqrt("
            'pow(sin(radians(t."dec_deg" - ?) / 2), 2) '
            '+ cos(radians(?)) * cos(radians(t."dec_deg")) '
            '* pow(sin(radians(t."ra_deg" - ?) / 2), 2))))) '
            "<= radians(?)"
        )
        return f"(NOT {inside})" if expr.negated else inside


def compile_query(
    query: Query, *, as_of: str | None = None, max_rows: int = VO_DEFAULT_MAX_ROWS
) -> CompiledQuery:
    """Compile a parsed query against the catalogue or refuse typed."""
    spec = get_table(query.table)
    judged = resolve_as_of(as_of)
    cap = require_int(max_rows, "max_rows", minimum=1, maximum=VO_MAX_ROWS)
    compiler = _Compiler(spec)
    if query.columns is None:
        columns = spec.columns
    else:
        columns = tuple(compiler.column(ref) for ref in query.columns)
        names = [column.name for column in columns]
        if len(set(names)) != len(names):
            raise refuse("duplicate_vo_column", "a column may be selected only once")
    select_sql = ", ".join(f't."{column.name}" AS "{column.name}"' for column in columns)
    where_parts = [f"({spec.access_sql})"]
    params: list[object] = list(spec.access_params(judged))
    if query.where is not None:
        where_parts.append(compiler.expr(query.where))
        params.extend(compiler._params)
    order_terms: list[str] = []
    ordered: set[str] = set()
    for term in query.order_by:
        column = compiler.column(term.column)
        ordered.add(column.name)
        order_terms.append(f't."{column.name}" {"DESC" if term.descending else "ASC"}')
    if spec.columns[0].name not in ordered:
        order_terms.append(f't."{spec.columns[0].name}" ASC')
    fetch = min(query.limit, cap) + 1 if query.limit is not None else cap + 1
    sql = "".join(
        (
            "SELECT ",
            select_sql,
            " FROM ",
            spec.source,
            " t WHERE ",
            " AND ".join(where_parts),
            " ORDER BY ",
            ", ".join(order_terms),
            " LIMIT ?",
        )
    )
    params.append(fetch)
    return CompiledQuery(spec, columns, sql, tuple(params), query.limit, cap, judged)


def validate_adql(text: str) -> dict[str, object]:
    """Parse and compile without executing; the saved-query save check."""
    compiled = compile_query(parse_adql(text))
    return {
        "table": compiled.spec.name,
        "columns": [column.name for column in compiled.columns],
        "limit": compiled.limit,
    }


def _math_available(store: Store) -> bool:
    try:
        store.conn.execute("SELECT asin(0.5)").fetchone()
    except sqlite3.Error:
        return False
    return True


def execute_query(
    store: Store,
    adql: str,
    *,
    as_of: str | None = None,
    max_rows: int = VO_DEFAULT_MAX_ROWS,
) -> dict[str, object]:
    """Run one ADQL subset query read-only; report truncation honestly."""
    compiled = compile_query(parse_adql(adql), as_of=as_of, max_rows=max_rows)
    if "asin(" in compiled.sql and not _math_available(store):
        raise unusable(
            "vo_math_unavailable",
            "CONTAINS needs SQLite math functions, which this build lacks",
        )
    conn = store.conn
    conn.execute("PRAGMA query_only = ON")
    try:
        fetched: list[Row] = [dict(row) for row in conn.execute(compiled.sql, compiled.params)]
    finally:
        conn.execute("PRAGMA query_only = OFF")
    truncated = compiled.cap_binds and len(fetched) > compiled.effective_cap
    records = fetched[: compiled.effective_cap]
    return {
        "table": compiled.spec.name,
        "as_of": compiled.as_of,
        "columns": [column.as_row() for column in compiled.columns],
        "records": records,
        "row_count": len(records),
        "limit": compiled.limit,
        "max_rows": compiled.max_rows,
        "truncated": truncated,
    }
