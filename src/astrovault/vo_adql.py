"""ADQL subset: tokens, AST, and typed parse failures.

Astrovault speaks a documented subset of ADQL (the IVOA query language)
over the VO catalogue: ``SELECT [TOP n] columns|* FROM table
[WHERE conditions] [ORDER BY column [ASC|DESC], ...] [LIMIT n]``.
Conditions are comparisons, ``IN`` lists, ``LIKE``, ``BETWEEN``,
``IS [NOT] NULL``, and the ``CONTAINS(POINT(...), CIRCLE(...))``
cone predicate, combined with ``AND``/``OR``/``NOT`` and
parentheses. Everything else — joins, subqueries, grouping,
functions, arithmetic, set operations — is refused with a typed
``adql_unsupported`` error naming the construct, never mis-parsed.

This module is the pure front end: a tokenizer and the AST shapes.
``vo_adql_parse`` is the recursive-descent parser; ``vo_query``
compiles the AST to parameterised SQL over allowlisted catalogue
identifiers with every value bound. Parse failures carry the
1-based character position of the offending token.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from astrovault.errors import ValidationError
from astrovault.vocab_vo import VO_MAX_ADQL_CHARS, VO_MAX_ADQL_TOKENS


class AdqlError(ValidationError):
    """An ADQL refusal with the character position that caused it."""

    def __init__(self, code: str, message: str, position: int) -> None:
        super().__init__(f"{message} (at character {position})", code=code)
        self.position = position


def parse_error(message: str, position: int) -> AdqlError:
    return AdqlError("adql_parse_error", message, position)


def unsupported(construct: str, position: int) -> AdqlError:
    return AdqlError(
        "adql_unsupported", f"{construct} is outside the supported ADQL subset", position
    )


@dataclass(frozen=True)
class Token:
    kind: str  # ident, number, string, op, punctuation kinds by symbol
    text: str
    position: int  # 1-based character offset
    value: object = None  # decoded literal for number/string tokens

    def is_keyword(self, word: str) -> bool:
        return self.kind == "ident" and self.text.upper() == word

    def describe(self) -> str:
        if self.kind == "eof":
            return "end of query"
        return repr(self.text)


_NUMBER_RE = re.compile(r"(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?")
_IDENT_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_TWO_CHAR_OPS = ("<=", ">=", "<>", "!=")
_SINGLE = {
    "(": "(",
    ")": ")",
    ",": ",",
    ";": ";",
    "*": "*",
    ".": ".",
    "-": "-",
    "+": "+",
    "/": "/",
    "%": "%",
}


def _string_token(text: str, start: int) -> tuple[Token, int]:
    """A single-quoted literal; a doubled quote is an escaped quote."""
    chars: list[str] = []
    index = start + 1
    while index < len(text):
        char = text[index]
        if char == "'":
            if index + 1 < len(text) and text[index + 1] == "'":
                chars.append("'")
                index += 2
                continue
            return Token("string", text[start : index + 1], start + 1, "".join(chars)), index + 1
        chars.append(char)
        index += 1
    raise parse_error("unterminated string literal", start + 1)


def _quoted_ident(text: str, start: int) -> tuple[Token, int]:
    """A double-quoted delimited identifier; doubled quotes escape."""
    chars: list[str] = []
    index = start + 1
    while index < len(text):
        char = text[index]
        if char == '"':
            if index + 1 < len(text) and text[index + 1] == '"':
                chars.append('"')
                index += 2
                continue
            return Token("qident", text[start : index + 1], start + 1, "".join(chars)), index + 1
        chars.append(char)
        index += 1
    raise parse_error("unterminated quoted identifier", start + 1)


def _number_token(text: str, start: int) -> tuple[Token, int]:
    match = _NUMBER_RE.match(text, start)
    assert match is not None  # noqa: S101 - caller checked a digit/dot start
    raw = match.group(0)
    if any(marker in raw for marker in (".", "e", "E")):
        value: int | float = float(raw)
        if not math.isfinite(value):
            raise parse_error(f"numeric literal out of range: {raw}", start + 1)
    else:
        value = int(raw)
        if value > 10**18:
            raise parse_error(f"integer literal out of range: {raw}", start + 1)
    return Token("number", raw, start + 1, value), match.end()


def tokenize(text: str) -> list[Token]:
    """Split ADQL text into tokens, refusing anything unlexable.

    Whitespace and SQL comments (``--`` line, ``/* */`` block) are
    skipped. The token list always ends with an ``eof`` token whose
    position is one past the last character.
    """
    if not isinstance(text, str) or not text.strip():
        raise parse_error("query text must not be blank", 1)
    if len(text) > VO_MAX_ADQL_CHARS:
        raise parse_error(f"query exceeds {VO_MAX_ADQL_CHARS} characters", VO_MAX_ADQL_CHARS + 1)
    tokens: list[Token] = []
    index = 0
    while index < len(text):
        char = text[index]
        if char.isspace():
            index += 1
        elif text.startswith("--", index):
            newline = text.find("\n", index)
            index = len(text) if newline < 0 else newline + 1
        elif text.startswith("/*", index):
            end = text.find("*/", index + 2)
            if end < 0:
                raise parse_error("unterminated block comment", index + 1)
            index = end + 2
        elif char == "'":
            token, index = _string_token(text, index)
            tokens.append(token)
        elif char == '"':
            token, index = _quoted_ident(text, index)
            tokens.append(token)
        elif char.isdigit() or (
            char == "." and index + 1 < len(text) and text[index + 1].isdigit()
        ):
            token, index = _number_token(text, index)
            tokens.append(token)
        elif char.isalpha() or char == "_":
            match = _IDENT_RE.match(text, index)
            assert match is not None  # noqa: S101 - alpha/underscore start
            tokens.append(Token("ident", match.group(0), index + 1))
            index = match.end()
        elif text[index : index + 2] in _TWO_CHAR_OPS:
            tokens.append(Token("op", text[index : index + 2], index + 1))
            index += 2
        elif char in "=<>":
            tokens.append(Token("op", char, index + 1))
            index += 1
        elif char in _SINGLE:
            tokens.append(Token(_SINGLE[char], char, index + 1))
            index += 1
        else:
            raise parse_error(f"unexpected character {char!r}", index + 1)
        if len(tokens) > VO_MAX_ADQL_TOKENS:
            raise parse_error(f"query exceeds {VO_MAX_ADQL_TOKENS} tokens", tokens[-1].position)
    tokens.append(Token("eof", "", len(text) + 1))
    return tokens


# --- AST -----------------------------------------------------------------
# Operands are catalogue columns or bound literals; expressions are the
# condition tree. The compiler (vo_query) validates columns against the
# table spec, so the parser stays table-agnostic.


@dataclass(frozen=True)
class ColumnRef:
    name: str
    qualifier: str | None
    position: int


@dataclass(frozen=True)
class Literal:
    value: int | float | str
    position: int


Operand = ColumnRef | Literal


@dataclass(frozen=True)
class Compare:
    left: Operand
    op: str
    right: Operand


@dataclass(frozen=True)
class InList:
    column: ColumnRef
    values: tuple[Literal, ...]
    negated: bool


@dataclass(frozen=True)
class Like:
    column: ColumnRef
    pattern: Literal
    negated: bool


@dataclass(frozen=True)
class Between:
    column: ColumnRef
    low: Literal
    high: Literal
    negated: bool


@dataclass(frozen=True)
class IsNull:
    column: ColumnRef
    negated: bool


@dataclass(frozen=True)
class Contains:
    """Cone predicate: POINT(ra_col, dec_col) inside CIRCLE(ra, dec, radius)."""

    ra_column: ColumnRef
    dec_column: ColumnRef
    ra_deg: float
    dec_deg: float
    radius_deg: float
    negated: bool
    position: int


@dataclass(frozen=True)
class And:
    left: Expr
    right: Expr


@dataclass(frozen=True)
class Or:
    left: Expr
    right: Expr


@dataclass(frozen=True)
class Not:
    expr: Expr


Expr = Compare | InList | Like | Between | IsNull | Contains | And | Or | Not


@dataclass(frozen=True)
class OrderTerm:
    column: ColumnRef
    descending: bool


@dataclass(frozen=True)
class Query:
    columns: tuple[ColumnRef, ...] | None  # None means SELECT *
    table: str
    table_position: int
    where: Expr | None
    order_by: tuple[OrderTerm, ...]
    limit: int | None
