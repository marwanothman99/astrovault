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
    OrderTerm,
    Query,
    Token,
    parse_error,
    tokenize,
    unsupported,
)
from astrovault.vocab_vo import VO_MAX_ADQL_DEPTH

_RESERVED = frozenset(
    "SELECT FROM WHERE ORDER BY ASC DESC LIMIT TOP AND OR NOT IN LIKE "
    "BETWEEN IS NULL CONTAINS POINT CIRCLE AS".split()
)
# Constructs refused by name wherever they appear as a clause.
_UNSUPPORTED_CLAUSES = {
    "JOIN": "joins",
    "INNER": "joins",
    "LEFT": "joins",
    "RIGHT": "joins",
    "FULL": "joins",
    "CROSS": "joins",
    "GROUP": "GROUP BY aggregation",
    "HAVING": "HAVING",
    "UNION": "set operations (UNION/INTERSECT/EXCEPT)",
    "INTERSECT": "set operations (UNION/INTERSECT/EXCEPT)",
    "EXCEPT": "set operations (UNION/INTERSECT/EXCEPT)",
    "DISTINCT": "DISTINCT",
    "CASE": "CASE expressions",
    "CAST": "CAST expressions",
    "EXISTS": "EXISTS subqueries",
    "OFFSET": "OFFSET paging (use LIMIT)",
    "FETCH": "FETCH FIRST paging (use LIMIT)",
    "INTO": "SELECT INTO",
    "WINDOW": "window functions",
    "OVER": "window functions",
}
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


class _Parser:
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
        if token.kind == "ident" and token.text.upper() in _UNSUPPORTED_CLAUSES:
            raise unsupported(_UNSUPPORTED_CLAUSES[token.text.upper()], token.position)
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
            if token.text.upper() in _UNSUPPORTED_CLAUSES:
                raise unsupported(_UNSUPPORTED_CLAUSES[token.text.upper()], token.position)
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

    def _predicate(self) -> Expr:
        token = self._peek
        if token.kind == "(":
            self._advance()
            if self._peek.is_keyword("SELECT"):
                raise unsupported("subqueries", self._peek.position)
            self._enter(token.position)
            try:
                expr = self._expr()
            finally:
                self._depth -= 1
            self._expect(")", "closing parenthesis")
            return expr
        if token.is_keyword("CONTAINS"):
            return self._contains()
        if token.kind == "ident" and token.text.upper() in _UNSUPPORTED_CLAUSES:
            raise unsupported(_UNSUPPORTED_CLAUSES[token.text.upper()], token.position)
        return self._comparison()

    def _operand(self) -> Operand:
        token = self._peek
        if token.kind in ("number", "string"):
            self._advance()
            assert isinstance(token.value, int | float | str)  # noqa: S101 - lexer sets it
            return Literal(token.value, token.position)
        if token.kind == "-":
            return self._signed_literal()
        if token.is_keyword("NULL"):
            raise parse_error("NULL is only tested with IS NULL", token.position)
        if token.kind == "ident" and token.text.upper() in ("TRUE", "FALSE"):
            raise unsupported("boolean literals", token.position)
        return self._column_ref()

    def _signed_literal(self) -> Literal:
        minus = self._expect("-", "minus sign")
        token = self._peek
        if token.kind != "number":
            raise parse_error("expected a number after '-'", token.position)
        self._advance()
        assert isinstance(token.value, int | float)  # noqa: S101 - lexer sets it
        return Literal(-token.value, minus.position)

    def _literal(self, what: str) -> Literal:
        operand = self._operand()
        if not isinstance(operand, Literal):
            raise parse_error(f"{what} must be a literal value", operand.position)
        return operand

    def _comparison(self) -> Expr:
        left = self._operand()
        token = self._peek
        if token.kind in ("+", "*", "-", "/", "%"):
            raise unsupported("arithmetic expressions", token.position)
        negated = self._accept_keyword("NOT")
        if (
            negated
            or token.is_keyword("IN")
            or token.is_keyword("LIKE")
            or token.is_keyword("BETWEEN")
        ):
            return self._set_predicate(left, negated)
        if self._accept_keyword("IS"):
            is_not = self._accept_keyword("NOT")
            self._expect_keyword("NULL")
            return IsNull(self._as_column(left, "IS NULL"), is_not)
        if token.kind != "op":
            raise parse_error(
                f"expected a comparison operator, found {token.describe()}", token.position
            )
        self._advance()
        right = self._operand()
        if isinstance(left, Literal) and isinstance(right, Literal):
            raise parse_error("a comparison needs at least one column", token.position)
        if self._peek.kind in ("+", "*", "-", "/", "%"):
            raise unsupported("arithmetic expressions", self._peek.position)
        return Compare(left, token.text, right)

    def _as_column(self, operand: Operand, construct: str) -> ColumnRef:
        if not isinstance(operand, ColumnRef):
            raise parse_error(f"{construct} needs a column on its left", operand.position)
        return operand

    def _set_predicate(self, left: Operand, negated: bool) -> Expr:
        column = self._as_column(left, "IN/LIKE/BETWEEN")
        if self._accept_keyword("IN"):
            self._expect("(", "opening parenthesis of IN list")
            if self._peek.is_keyword("SELECT"):
                raise unsupported("subqueries in IN", self._peek.position)
            values = [self._literal("IN list values")]
            while self._accept(","):
                values.append(self._literal("IN list values"))
            self._expect(")", "closing parenthesis of IN list")
            return InList(column, tuple(values), negated)
        if self._accept_keyword("LIKE"):
            pattern = self._literal("LIKE pattern")
            if not isinstance(pattern.value, str):
                raise parse_error("LIKE pattern must be a string literal", pattern.position)
            return Like(column, pattern, negated)
        if self._accept_keyword("BETWEEN"):
            low = self._literal("BETWEEN bounds")
            self._expect_keyword("AND")
            high = self._literal("BETWEEN bounds")
            return Between(column, low, high, negated)
        raise parse_error(
            f"expected IN, LIKE, or BETWEEN after NOT, found {self._peek.describe()}",
            self._peek.position,
        )

    def _contains(self) -> Contains:
        start = self._expect_keyword("CONTAINS")
        self._expect("(", "opening parenthesis of CONTAINS")
        if not self._peek.is_keyword("POINT"):
            raise parse_error(
                "CONTAINS takes POINT(...) first, then CIRCLE(...)", self._peek.position
            )
        self._advance()
        self._expect("(", "opening parenthesis of POINT")
        self._frame()
        self._expect(",", "comma after POINT frame")
        ra_column = self._column_ref()
        self._expect(",", "comma between POINT columns")
        dec_column = self._column_ref()
        self._expect(")", "closing parenthesis of POINT")
        self._expect(",", "comma between POINT and CIRCLE")
        if not self._peek.is_keyword("CIRCLE"):
            raise parse_error("CONTAINS second argument must be CIRCLE(...)", self._peek.position)
        self._advance()
        self._expect("(", "opening parenthesis of CIRCLE")
        self._frame()
        numbers = []
        for _ in range(3):
            self._expect(",", "comma in CIRCLE arguments")
            numbers.append(self._signed_number())
        self._expect(")", "closing parenthesis of CIRCLE")
        self._expect(")", "closing parenthesis of CONTAINS")
        ra_deg, dec_deg, radius_deg = numbers
        if not 0.0 <= ra_deg < 360.0 or not -90.0 <= dec_deg <= 90.0:
            raise parse_error("CIRCLE centre is outside the sky", start.position)
        if not 0.0 < radius_deg <= 180.0:
            raise parse_error("CIRCLE radius must be in (0, 180] degrees", start.position)
        negated = False
        if self._peek.kind == "op":
            op = self._advance()
            value = self._signed_number()
            if op.text in ("=",) and value in (0.0, 1.0):
                negated = value == 0.0
            elif op.text in ("<>", "!=") and value in (0.0, 1.0):
                negated = value == 1.0
            else:
                raise parse_error("CONTAINS compares only as = 1, = 0, <> 1, or <> 0", op.position)
        return Contains(ra_column, dec_column, ra_deg, dec_deg, radius_deg, negated, start.position)

    def _frame(self) -> None:
        token = self._peek
        if token.kind != "string":
            raise parse_error("coordinate frame must be a string literal", token.position)
        self._advance()
        if str(token.value).upper() != "ICRS":
            raise unsupported(f"coordinate frame {token.value!r} (only 'ICRS')", token.position)

    def _signed_number(self) -> float:
        sign = -1.0 if self._accept("-") else 1.0
        token = self._peek
        if token.kind != "number":
            raise parse_error(f"expected a number, found {token.describe()}", token.position)
        self._advance()
        assert isinstance(token.value, int | float)  # noqa: S101 - lexer sets it
        return sign * float(token.value)


def parse_adql(text: str) -> Query:
    """Parse ADQL subset text into a :class:`Query` AST or refuse typed."""
    return _Parser(tokenize(text)).parse()
