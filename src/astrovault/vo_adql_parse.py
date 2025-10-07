"""Recursive-descent parser for the supported ADQL subset.

Grammar (keywords case-insensitive)::

    query      := SELECT [TOP n] select_list FROM table
                  [WHERE expr] [ORDER BY term [, term]*] [LIMIT n] [;]
    select_list:= * | column [, column]*
    expr       := and_expr [OR and_expr]*
    and_expr   := not_expr [AND not_expr]*
    not_expr   := NOT not_expr | predicate
    predicate  := ( expr ) | contains | comparison
    comparison := operand (op operand | IS [NOT] NULL
                  | [NOT] IN (literal [, literal]*)
                  | [NOT] LIKE string
                  | [NOT] BETWEEN literal AND literal)
    contains   := CONTAINS(POINT('ICRS', col, col),
                          CIRCLE('ICRS', ra, dec, radius)) [= 1 | = 0]

Constructs outside the grammar that ADQL/SQL users reach for — joins,
subqueries, grouping, set operations, functions, arithmetic — raise
``adql_unsupported`` naming the construct; malformed subset syntax
raises ``adql_parse_error``. Both carry the character position.
Nesting depth, token count, and text length are bounded (vocab_vo),
and AND/OR chains build balanced trees, so no input can exhaust the
parser stack.
"""

from __future__ import annotations

from astrovault.vo_adql import (
    And,
    ColumnRef,
    Expr,
    Not,
    Or,
    OrderTerm,
    Query,
    Token,
    parse_error,
    tokenize,
    unsupported,
)
from astrovault.vo_adql_predicates import PredicateMixin
from astrovault.vocab_vo import UNSUPPORTED_CLAUSES, VO_MAX_ADQL_DEPTH

_RESERVED = frozenset(
    "SELECT FROM WHERE ORDER BY ASC DESC LIMIT TOP AND OR NOT IN LIKE "
    "BETWEEN IS NULL CONTAINS POINT CIRCLE AS".split()
)
_NON_SELECT = frozenset(
    "INSERT UPDATE DELETE CREATE DROP ALTER TRUNCATE REPLACE GRANT REVOKE VALUES".split()
)


def _balanced(parts: list[Expr], combine: type[And] | type[Or]) -> Expr:
    """Fold an AND/OR chain into a balanced tree (bounded depth)."""
    while len(parts) > 1:
        folded: list[Expr] = []
        for index in range(0, len(parts) - 1, 2):
            folded.append(combine(parts[index], parts[index + 1]))
        if len(parts) % 2:
            folded.append(parts[-1])
        parts = folded
    return parts[0]


class _Parser(PredicateMixin):
    def __init__(self, tokens: list[Token]) -> None:
        self._tokens = tokens
        self._index = 0
        self._depth = 0

    @property
    def _peek(self) -> Token:
        # Clamped at the eof token: advancing past the end keeps
        # reporting end-of-query instead of indexing off the list.
        return self._tokens[min(self._index, len(self._tokens) - 1)]

    def _advance(self) -> Token:
        token = self._peek
        self._index += 1
        return token

    def _accept_keyword(self, word: str) -> bool:
        if self._peek.is_keyword(word):
            self._advance()
            return True
        return False

    def _expect_keyword(self, word: str) -> Token:
        if not self._peek.is_keyword(word):
            raise parse_error(
                f"expected {word}, found {self._peek.describe()}", self._peek.position
            )
        return self._advance()

    def _accept(self, kind: str) -> bool:
        if self._peek.kind == kind:
            self._advance()
            return True
        return False

    def _expect(self, kind: str, what: str) -> Token:
        if self._peek.kind != kind:
            raise parse_error(
                f"expected {what}, found {self._peek.describe()}", self._peek.position
            )
        return self._advance()

    def _enter(self, position: int) -> None:
        self._depth += 1
        if self._depth > VO_MAX_ADQL_DEPTH:
            raise parse_error(f"conditions nest deeper than {VO_MAX_ADQL_DEPTH}", position)

    # -- top level --------------------------------------------------------
    def parse(self) -> Query:
        first = self._peek
        if first.kind == "ident" and first.text.upper() in _NON_SELECT:
            raise unsupported(f"{first.text.upper()} statements", first.position)
        if not first.is_keyword("SELECT"):
            raise parse_error(f"expected SELECT, found {first.describe()}", first.position)
        self._advance()
        if self._peek.is_keyword("DISTINCT"):
            raise unsupported("DISTINCT", self._peek.position)
        limit = self._row_limit() if self._accept_keyword("TOP") else None
        columns = self._select_list()
        self._expect_keyword("FROM")
        if self._peek.kind == "(":
            raise unsupported("subqueries in FROM", self._peek.position)
        table = self._identifier("table name")
        if self._peek.kind == ".":
            raise unsupported("schema-qualified table names", self._peek.position)
        where = self._expr() if self._accept_keyword("WHERE") else None
        order_by = self._order_by() if self._peek.is_keyword("ORDER") else ()
        if self._accept_keyword("LIMIT"):
            if limit is not None:
                raise parse_error("give TOP or LIMIT, not both", self._peek.position)
            limit = self._row_limit()
        self._finish()
        table_name = str(table.value) if table.kind == "qident" else table.text
        return Query(columns, table_name, table.position, where, order_by, limit)

    def _finish(self) -> None:
        if self._accept(";") and self._peek.kind != "eof":
            raise unsupported("multiple statements", self._peek.position)
        token = self._peek
        if token.kind == "eof":
            return
        if token.kind == "ident" and token.text.upper() in UNSUPPORTED_CLAUSES:
            raise unsupported(UNSUPPORTED_CLAUSES[token.text.upper()], token.position)
        raise parse_error(f"unexpected {token.describe()} after query", token.position)

    def _row_limit(self) -> int:
        token = self._peek
        if token.kind != "number" or not isinstance(token.value, int):
            raise parse_error("row limit must be a non-negative integer", token.position)
        self._advance()
        return token.value

    def _identifier(self, what: str) -> Token:
        token = self._peek
        if token.kind == "qident":
            return self._advance()
        if token.kind == "ident" and token.text.upper() not in _RESERVED:
            if token.text.upper() in UNSUPPORTED_CLAUSES:
                raise unsupported(UNSUPPORTED_CLAUSES[token.text.upper()], token.position)
            return self._advance()
        raise parse_error(f"expected {what}, found {token.describe()}", token.position)

    def _select_list(self) -> tuple[ColumnRef, ...] | None:
        if self._accept("*"):
            return None
        columns = [self._column_ref()]
        while self._accept(","):
            columns.append(self._column_ref())
        if self._peek.is_keyword("AS"):
            raise unsupported("column aliases (AS)", self._peek.position)
        return tuple(columns)

    def _column_ref(self) -> ColumnRef:
        token = self._identifier("column name")
        name = str(token.value) if token.kind == "qident" else token.text
        if self._peek.kind == "(":
            raise unsupported(f"function {name.upper()}()", token.position)
        if self._accept("."):
            column = self._identifier("column name after qualifier")
            column_name = str(column.value) if column.kind == "qident" else column.text
            return ColumnRef(column_name, name, token.position)
        return ColumnRef(name, None, token.position)

    def _order_by(self) -> tuple[OrderTerm, ...]:
        self._expect_keyword("ORDER")
        self._expect_keyword("BY")
        terms = [self._order_term()]
        while self._accept(","):
            terms.append(self._order_term())
        return tuple(terms)

    def _order_term(self) -> OrderTerm:
        if self._peek.kind == "number":
            raise unsupported("ordering by column position", self._peek.position)
        column = self._column_ref()
        descending = self._accept_keyword("DESC")
        if not descending:
            self._accept_keyword("ASC")
        return OrderTerm(column, descending)

    # -- conditions ---------------------------------------------------------
    def _expr(self) -> Expr:
        parts = [self._and_expr()]
        while self._accept_keyword("OR"):
            parts.append(self._and_expr())
        return _balanced(parts, Or)

    def _and_expr(self) -> Expr:
        parts = [self._not_expr()]
        while self._accept_keyword("AND"):
            parts.append(self._not_expr())
        return _balanced(parts, And)

    def _not_expr(self) -> Expr:
        token = self._peek
        if self._accept_keyword("NOT"):
            self._enter(token.position)
            try:
                return Not(self._not_expr())
            finally:
                self._depth -= 1
        return self._predicate()


def parse_adql(text: str) -> Query:
    """Parse ADQL subset text into a :class:`Query` AST or refuse typed."""
    return _Parser(tokenize(text)).parse()
