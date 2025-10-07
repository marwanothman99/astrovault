"""Predicate parsing for the ADQL subset: comparisons and CONTAINS.

Split from ``vo_adql_parse`` so each module stays reviewable: the
parser class there owns the statement shape and boolean structure,
this mixin owns leaf predicates — comparisons, ``IN``/``LIKE``/
``BETWEEN``/``IS NULL``, and the ``CONTAINS(POINT, CIRCLE)`` cone
predicate with its frame and range validation. The mixin talks to
its host parser through the ``_ParserHost`` protocol only.
"""

from __future__ import annotations

from typing import Protocol

from astrovault.vo_adql import (
    Between,
    ColumnRef,
    Compare,
    Contains,
    Expr,
    InList,
    IsNull,
    Like,
    Literal,
    Operand,
    Token,
    parse_error,
    unsupported,
)
from astrovault.vocab_vo import UNSUPPORTED_CLAUSES


class _ParserHost(Protocol):  # pragma: no cover - typing protocol, no runtime body
    """The host-parser surface predicate parsing depends on."""

    _depth: int

    @property
    def _peek(self) -> Token: ...

    def _advance(self) -> Token: ...

    def _accept_keyword(self, word: str) -> bool: ...

    def _expect_keyword(self, word: str) -> Token: ...

    def _accept(self, kind: str) -> bool: ...

    def _expect(self, kind: str, what: str) -> Token: ...

    def _enter(self, position: int) -> None: ...

    def _expr(self) -> Expr: ...

    def _column_ref(self) -> ColumnRef: ...

    def _predicate(self) -> Expr: ...

    def _operand(self) -> Operand: ...

    def _signed_literal(self) -> Literal: ...

    def _literal(self, what: str) -> Literal: ...

    def _comparison(self) -> Expr: ...

    def _as_column(self, operand: Operand, construct: str) -> ColumnRef: ...

    def _set_predicate(self, left: Operand, negated: bool) -> Expr: ...

    def _contains(self) -> Contains: ...

    def _frame(self) -> None: ...

    def _signed_number(self) -> float: ...


class PredicateMixin:
    """Leaf-predicate methods mixed into the ADQL parser."""

    def _predicate(self: _ParserHost) -> Expr:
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
        if token.kind == "ident" and token.text.upper() in UNSUPPORTED_CLAUSES:
            raise unsupported(UNSUPPORTED_CLAUSES[token.text.upper()], token.position)
        return self._comparison()

    def _operand(self: _ParserHost) -> Operand:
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

    def _signed_literal(self: _ParserHost) -> Literal:
        minus = self._expect("-", "minus sign")
        token = self._peek
        if token.kind != "number":
            raise parse_error("expected a number after '-'", token.position)
        self._advance()
        assert isinstance(token.value, int | float)  # noqa: S101 - lexer sets it
        return Literal(-token.value, minus.position)

    def _literal(self: _ParserHost, what: str) -> Literal:
        operand = self._operand()
        if not isinstance(operand, Literal):
            raise parse_error(f"{what} must be a literal value", operand.position)
        return operand

    def _comparison(self: _ParserHost) -> Expr:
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

    def _as_column(self: _ParserHost, operand: Operand, construct: str) -> ColumnRef:
        if not isinstance(operand, ColumnRef):
            raise parse_error(f"{construct} needs a column on its left", operand.position)
        return operand

    def _set_predicate(self: _ParserHost, left: Operand, negated: bool) -> Expr:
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

    def _contains(self: _ParserHost) -> Contains:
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

    def _frame(self: _ParserHost) -> None:
        token = self._peek
        if token.kind != "string":
            raise parse_error("coordinate frame must be a string literal", token.position)
        self._advance()
        if str(token.value).upper() != "ICRS":
            raise unsupported(f"coordinate frame {token.value!r} (only 'ICRS')", token.position)

    def _signed_number(self: _ParserHost) -> float:
        sign = -1.0 if self._accept("-") else 1.0
        token = self._peek
        if token.kind != "number":
            raise parse_error(f"expected a number, found {token.describe()}", token.position)
        self._advance()
        assert isinstance(token.value, int | float)  # noqa: S101 - lexer sets it
        return sign * float(token.value)
