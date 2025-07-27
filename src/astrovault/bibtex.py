"""BibTeX subset parser and renderer: pure text in, entries out.

The parser accepts the subset observatory bibliographies actually
use: ``@type{key, field = value, ...}`` entries (parentheses also
delimit), braced values with nested braces, quoted values, bare
numbers and ``@string`` macros, ``#`` concatenation, ``@comment`` and
``@preamble`` blocks, and ``%`` comments between entries. Field
values are cleaned for storage: protective braces come off,
whitespace collapses, and common LaTeX escapes and accents decode
to Unicode (``\\'e`` is é, ``\\&`` is &, ``--`` is an en dash).
Author lists split on top-level ``and`` only, so a braced corporate
author containing "and" stays one author.

Parsing never raises on text input: malformed entries produce
entry errors (index, key when known, line, stable code, message)
and the scanner resynchronises at the next entry, so one broken
entry cannot hide the rest of the file. The renderer is the exact
inverse for the exported subset: it escapes braces, ``& % $ # _``,
backslash, tilde, and caret, and writes other Unicode as UTF-8
as-is (the biblatex convention), so export then import round-trips
titles, authors, venues, years, and identifiers unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from astrovault.latex_text import clean_value, split_authors

_MONTHS = {
    name: str(index)
    for index, name in enumerate(
        ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"),
        start=1,
    )
}


@dataclass(frozen=True)
class BibEntry:
    """One parsed entry: type, citation key, cleaned fields, authors."""

    entry_type: str
    key: str
    fields: dict[str, str] = field(default_factory=dict)
    authors: tuple[str, ...] = ()
    line: int = 1
    index: int = 1


class _Scanner:
    """Index scanner over the source; every failure is an entry error."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.pos = 0
        self.macros: dict[str, str] = dict(_MONTHS)
        self.entries: list[BibEntry] = []
        self.errors: list[dict[str, object]] = []

    def line_at(self, pos: int) -> int:
        return self.text.count("\n", 0, pos) + 1

    def error(self, code: str, message: str, key: str = "") -> None:
        self.errors.append(
            {
                "entry": len(self.entries) + len(self.errors) + 1,
                "key": key or None,
                "line": self.line_at(self.pos),
                "error": code,
                "message": message,
            }
        )

    def peek(self) -> str:
        """Character at the cursor, or "" at end of input."""
        return self.text[self.pos] if self.pos < len(self.text) else ""

    def expect(self, char: str) -> bool:
        """Consume ``char`` at the cursor when present."""
        if self.peek() != char:
            return False
        self.pos += 1
        return True

    def take_while(self, stops: str) -> str:
        """Consume and return text up to any character in ``stops``."""
        start = self.pos
        while self.peek() and self.peek() not in stops:
            self.pos += 1
        return self.text[start : self.pos]

    def skip_space(self) -> None:
        while True:
            char = self.peek()
            if char.isspace():
                self.pos += 1
            elif char == "%":
                self.take_while("\n")
            else:
                return

    def resync(self) -> None:
        found = self.text.find("\n@", self.pos)
        self.pos = len(self.text) if found < 0 else found + 1

    def read_name(self) -> str:
        start = self.pos
        while (char := self.peek()) and (char.isalnum() or char in "_-"):
            self.pos += 1
        return self.text[start : self.pos]

    def _escaped(self, char: str) -> bool:
        """Consume a backslash escape at the cursor, if present."""
        if char != "\\":
            return False
        self.pos += 2
        return True

    def read_delimited(self, quoted: bool) -> str | None:
        """Raw contents of a {...} or "..." value at the cursor.

        Braces nest in both forms; a quoted value ends at a quote at
        brace depth zero, a braced value at its matching close brace.
        Backslash escapes never delimit. None when unterminated.
        """
        depth = 0
        start = self.pos
        self.pos += 1 if quoted else 0
        while char := self.peek():
            if self._escaped(char):
                continue
            if char == "{":
                depth += 1
            elif char == "}" and depth > (0 if quoted else 1):
                depth -= 1
            elif char == ('"' if quoted else "}"):
                raw = self.text[start + 1 : self.pos]
                self.expect(char)
                return raw
            self.pos += 1
        return None

    def read_value(self) -> str | None:
        """One field value with # concatenation; raw (uncleaned) text."""
        parts: list[str] = []
        while True:
            self.skip_space()
            char = self.peek()
            if not char:
                return None
            if char == "{":
                raw = self.read_delimited(quoted=False)
            elif char == '"':
                raw = self.read_delimited(quoted=True)
            else:
                token = self.take_while(",}#) \t\r\n")
                if not token:
                    return None
                raw = self.macros.get(token.lower(), token)
            if raw is None:
                return None
            parts.append(raw)
            self.skip_space()
            if self.expect("#"):
                continue
            return "".join(parts)

    def skip_block(self, close: str) -> bool:
        depth = 1
        while char := self.peek():
            if self._escaped(char):
                continue
            if char in "{(":
                depth += 1
            elif char in "})":
                depth -= 1
                if depth == 0:
                    self.expect(char)
                    return True
            self.pos += 1
        return False

    def parse(self) -> tuple[list[BibEntry], list[dict[str, object]]]:
        while True:
            self.skip_space()
            if not self.peek():
                return self.entries, self.errors
            if self.peek() != "@":
                # Free text between entries is commentary in BibTeX.
                self.resync()
                continue
            self.parse_entry()

    def parse_entry(self) -> None:
        start_line = self.line_at(self.pos)
        self.expect("@")
        entry_type = self.read_name().lower()
        self.skip_space()
        if not entry_type or not self.peek() or self.peek() not in "{(":
            self.error("bibtex_entry_malformed", "expected @type{key, ...}")
            self.resync()
            return
        close = "}" if self.peek() == "{" else ")"
        self.expect("{" if close == "}" else "(")
        if entry_type in ("comment", "preamble"):
            if not self.skip_block(close):
                self.error("bibtex_entry_unterminated", f"unterminated @{entry_type} block")
            return
        if entry_type == "string":
            self.parse_string(close)
            return
        self.skip_space()
        key = self.take_while(f",{close}").strip()
        if not key:
            self.error("bibtex_key_missing", f"@{entry_type} entry has no citation key")
            self.resync()
            return
        fields: dict[str, str] = {}
        authors: tuple[str, ...] = ()
        while True:
            self.skip_space()
            char = self.peek()
            if not char:
                self.error("bibtex_entry_unterminated", f"entry {key} is not closed", key)
                return
            if self.expect(close):
                break
            if self.expect(","):
                continue
            name = self.read_name().lower()
            self.skip_space()
            if not name or not self.expect("="):
                self.error("bibtex_field_malformed", f"entry {key}: expected field = value", key)
                self.resync()
                return
            raw = self.read_value()
            if raw is None:
                self.error(
                    "bibtex_value_unterminated", f"entry {key}: unterminated {name} value", key
                )
                return
            if name in fields:
                self.error("bibtex_field_duplicate", f"entry {key}: duplicate field {name}", key)
                self.resync()
                return
            fields[name] = clean_value(raw)
            if name == "author":
                authors = split_authors(raw)
        index = len(self.entries) + len(self.errors) + 1
        self.entries.append(BibEntry(entry_type, key, fields, authors, start_line, index))

    def parse_string(self, close: str) -> None:
        self.skip_space()
        name = self.read_name().lower()
        self.skip_space()
        if not name or not self.expect("="):
            self.error("bibtex_string_malformed", "expected @string{name = value}")
            self.resync()
            return
        raw = self.read_value()
        if raw is None:
            self.error("bibtex_value_unterminated", "unterminated @string value")
            return
        self.macros[name] = raw
        self.skip_space()
        if not self.expect(close):
            self.error("bibtex_string_malformed", "@string block is not closed")
            self.resync()


def parse_bibtex(text: str | bytes) -> tuple[list[BibEntry], list[dict[str, object]]]:
    """Parse BibTeX text into entries and entry errors; never raises."""
    if isinstance(text, bytes):
        try:
            text = text.decode("utf-8")
        except UnicodeDecodeError:
            return [], [
                {
                    "entry": 1,
                    "key": None,
                    "line": 1,
                    "error": "bibtex_not_text",
                    "message": "BibTeX input is not UTF-8 text",
                }
            ]
    try:
        return _Scanner(text).parse()
    except Exception as exc:  # fuzz guard: malformed input, never a traceback
        return [], [
            {
                "entry": 1,
                "key": None,
                "line": 1,
                "error": "bibtex_unparseable",
                "message": f"could not parse BibTeX input: {exc}",
            }
        ]
