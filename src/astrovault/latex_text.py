"""LaTeX-flavoured text: cleaning imported values, escaping exported ones.

Imported BibTeX values are cleaned for storage: protective braces
come off, whitespace collapses, and common LaTeX escapes and accents
decode to Unicode (``\\'e`` is é, ``\\&`` is &, ``--`` is an en
dash). Author lists split on top-level ``and`` only, so a braced
corporate author containing "and" stays one author. The renderer is
the exact inverse for the exported subset: it escapes braces,
``& % $ # _``, backslash, tilde, and caret, and writes other Unicode
as UTF-8 as-is (the biblatex convention), so export then import
round-trips titles, authors, venues, years, and identifiers.
"""

from __future__ import annotations

import re
import unicodedata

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
