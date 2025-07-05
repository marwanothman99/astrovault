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

import re
import unicodedata
from dataclasses import dataclass, field

_MONTHS = {
    name: str(index)
    for index, name in enumerate(
        ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"),
        start=1,
    )
}

_ACCENTS = {
    "'": "́",
    "`": "̀",
    '"': "̈",
    "^": "̂",
    "~": "̃",
    "=": "̄",
    ".": "̇",
    "u": "̆",
    "v": "̌",
    "H": "̋",
    "c": "̧",
    "d": "̣",
    "b": "̱",
    "r": "̊",
    "k": "̨",
}
_SPECIALS = {
    "aa": "å",
    "ae": "æ",
    "oe": "œ",
    "o": "ø",
    "ss": "ß",
    "l": "ł",
    "i": "\u0131",
    "j": "ȷ",
    "textasciitilde": "~",
    "textasciicircum": "^",
    "textbackslash": "\\",
}
_ESCAPED = {"&": "&", "%": "%", "$": "$", "#": "#", "_": "_", "{": "{", "}": "}"}
_ACCENT_RE = re.compile(r"\\(['`\"^~=.uvHcdb rk])\{?([A-Za-z])\}?")
_COMMAND_RE = re.compile(r"\\([A-Za-z]+)\s*\{([^{}]*)\}")
_BARE_COMMAND_RE = re.compile(r"\\([A-Za-z]+)")


@dataclass(frozen=True)
class BibEntry:
    """One parsed entry: type, citation key, cleaned fields, authors."""

    entry_type: str
    key: str
    fields: dict[str, str] = field(default_factory=dict)
    authors: tuple[str, ...] = ()
    line: int = 1
    index: int = 1


def clean_value(raw: str) -> str:
    """Decode LaTeX escapes/accents and strip protective braces."""
    text = raw
    # Escaped specials ride through cleaning as private-use placeholders
    # so the brace/tilde/backslash stripping below cannot eat them.
    placeholders: dict[str, str] = {}
    for command, replacement in _SPECIALS.items():
        mark = chr(0xE000 + len(placeholders))
        placeholders[mark] = replacement
        text = text.replace(f"\\{command}", mark)
    for char, replacement in _ESCAPED.items():
        mark = chr(0xE000 + len(placeholders))
        placeholders[mark] = replacement
        text = text.replace(f"\\{char}", mark)

    def accent(match: re.Match[str]) -> str:
        mark = _ACCENTS.get(match.group(1).strip(), "")
        return unicodedata.normalize("NFC", match.group(2) + mark)

    text = _ACCENT_RE.sub(accent, text)
    text = _COMMAND_RE.sub(lambda m: m.group(2), text)
    text = _BARE_COMMAND_RE.sub("", text)
    text = text.replace("---", "\u2014").replace("--", "\u2013")
    text = text.replace("``", "“").replace("''", "”").replace("~", " ")
    text = text.replace("{", "").replace("}", "").replace("\\", "")
    for mark, replacement in placeholders.items():
        text = text.replace(mark, replacement)
    return " ".join(text.split())


def split_authors(raw: str) -> tuple[str, ...]:
    """Split a raw author value on top-level ``and``; clean each name."""
    parts: list[str] = []
    depth = 0
    start = 0
    index = 0
    while index < len(raw):
        char = raw[index]
        if char == "{":
            depth += 1
        elif char == "}":
            depth = max(0, depth - 1)
        elif depth == 0 and raw[index : index + 5].lower() == " and ":
            parts.append(raw[start:index])
            index += 5
            start = index
            continue
        index += 1
    parts.append(raw[start:])
    return tuple(name for name in (clean_value(part) for part in parts) if name)


def escape_bibtex(text: str) -> str:
    """Escape one field value for braced BibTeX output; Unicode as-is."""
    out: list[str] = []
    for char in text:
        if char == "\\":
            out.append("\\textbackslash{}")
        elif char in "{}&%$#_":
            out.append("\\" + char)
        elif char == "~":
            out.append("\\textasciitilde{}")
        elif char == "^":
            out.append("\\textasciicircum{}")
        else:
            out.append(char)
    return "".join(out)


def render_entry(entry_type: str, key: str, fields: list[tuple[str, str]]) -> str:
    """Render one entry with fields in the stated order."""
    lines = [f"@{entry_type}{{{key},"]
    for name, value in fields:
        lines.append(f"  {name} = {{{escape_bibtex(value)}}},")
    lines.append("}")
    return "\n".join(lines) + "\n"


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

    def skip_space(self) -> None:
        while self.pos < len(self.text):
            char = self.text[self.pos]
            if char.isspace():
                self.pos += 1
            elif char == "%":
                while self.pos < len(self.text) and self.text[self.pos] != "\n":
                    self.pos += 1
            else:
                return

    def resync(self) -> None:
        found = self.text.find("\n@", self.pos)
        self.pos = len(self.text) if found < 0 else found + 1

    def read_name(self) -> str:
        start = self.pos
        while self.pos < len(self.text) and (
            self.text[self.pos].isalnum() or self.text[self.pos] in "_-"
        ):
            self.pos += 1
        return self.text[start : self.pos]

    def read_braced(self) -> str | None:
        """Raw contents of a {...} value at the cursor, or None."""
        depth = 0
        start = self.pos
        while self.pos < len(self.text):
            char = self.text[self.pos]
            if char == "\\":
                self.pos += 2
                continue
            if char == "{":
                depth += 1
            elif char == "}":
                depth -= 1
                if depth == 0:
                    raw = self.text[start + 1 : self.pos]
                    self.pos += 1
                    return raw
            self.pos += 1
        return None

    def read_quoted(self) -> str | None:
        depth = 0
        start = self.pos
        self.pos += 1
        while self.pos < len(self.text):
            char = self.text[self.pos]
            if char == "\\":
                self.pos += 2
                continue
            if char == "{":
                depth += 1
            elif char == "}" and depth:
                depth -= 1
            elif char == '"' and depth == 0:
                raw = self.text[start + 1 : self.pos]
                self.pos += 1
                return raw
            self.pos += 1
        return None

    def read_value(self) -> str | None:
        """One field value with # concatenation; raw (uncleaned) text."""
        parts: list[str] = []
        while True:
            self.skip_space()
            if self.pos >= len(self.text):
                return None
            char = self.text[self.pos]
            if char == "{":
                raw = self.read_braced()
            elif char == '"':
                raw = self.read_quoted()
            else:
                start = self.pos
                while self.pos < len(self.text) and self.text[self.pos] not in ",}#) \t\r\n":
                    self.pos += 1
                token = self.text[start : self.pos]
                if not token:
                    return None
                raw = self.macros.get(token.lower(), token)
            if raw is None:
                return None
            parts.append(raw)
            self.skip_space()
            if self.pos < len(self.text) and self.text[self.pos] == "#":
                self.pos += 1
                continue
            return "".join(parts)

    def skip_block(self, close: str) -> bool:
        depth = 1
        while self.pos < len(self.text):
            char = self.text[self.pos]
            if char == "\\":
                self.pos += 2
                continue
            if char in "{(":
                depth += 1
            elif char in "})":
                depth -= 1
                if depth == 0:
                    self.pos += 1
                    return True
            self.pos += 1
        return False

    def parse(self) -> tuple[list[BibEntry], list[dict[str, object]]]:
        while True:
            self.skip_space()
            if self.pos >= len(self.text):
                return self.entries, self.errors
            if self.text[self.pos] != "@":
                # Free text between entries is commentary in BibTeX.
                self.resync()
                continue
            self.parse_entry()

    def parse_entry(self) -> None:
        start_line = self.line_at(self.pos)
        self.pos += 1
        entry_type = self.read_name().lower()
        self.skip_space()
        if not entry_type or self.pos >= len(self.text) or self.text[self.pos] not in "{(":
            self.error("bibtex_entry_malformed", "expected @type{key, ...}")
            self.resync()
            return
        close = "}" if self.text[self.pos] == "{" else ")"
        self.pos += 1
        if entry_type in ("comment", "preamble"):
            if not self.skip_block(close):
                self.error("bibtex_entry_unterminated", f"unterminated @{entry_type} block")
            return
        if entry_type == "string":
            self.parse_string(close)
            return
        self.skip_space()
        key_start = self.pos
        while self.pos < len(self.text) and self.text[self.pos] not in f",{close}":
            self.pos += 1
        key = self.text[key_start : self.pos].strip()
        if not key:
            self.error("bibtex_key_missing", f"@{entry_type} entry has no citation key")
            self.resync()
            return
        fields: dict[str, str] = {}
        authors: tuple[str, ...] = ()
        while True:
            self.skip_space()
            if self.pos >= len(self.text):
                self.error("bibtex_entry_unterminated", f"entry {key} is not closed", key)
                return
            char = self.text[self.pos]
            if char == close:
                self.pos += 1
                break
            if char == ",":
                self.pos += 1
                continue
            name = self.read_name().lower()
            self.skip_space()
            if not name or self.pos >= len(self.text) or self.text[self.pos] != "=":
                self.error("bibtex_field_malformed", f"entry {key}: expected field = value", key)
                self.resync()
                return
            self.pos += 1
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
        if not name or self.pos >= len(self.text) or self.text[self.pos] != "=":
            self.error("bibtex_string_malformed", "expected @string{name = value}")
            self.resync()
            return
        self.pos += 1
        raw = self.read_value()
        if raw is None:
            self.error("bibtex_value_unterminated", "unterminated @string value")
            return
        self.macros[name] = raw
        self.skip_space()
        if self.pos < len(self.text) and self.text[self.pos] == close:
            self.pos += 1
        else:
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
