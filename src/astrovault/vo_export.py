"""Deterministic export of VO query and cone results.

Three formats over the shared result shape (``columns`` specs plus
``records``): JSON is the full payload, CSV is header plus rows,
and VOTable is the documented subset — one ``RESOURCE``/``TABLE``,
a ``FIELD`` per column carrying datatype, unit, and UCD with a
``DESCRIPTION``, and ``TABLEDATA`` rows of ``TR``/``TD``. Nulls are
empty cells in CSV and VOTable. Text is XML-escaped, characters
XML 1.0 cannot carry become U+FFFD, and floats render with Python's
shortest round-trip ``repr``, so the same result always exports
byte-identically. ``INFO`` elements record the as-of date and, when
present, truncation or cone totals, so a partial export says so in
the file itself.
"""

from __future__ import annotations

import csv
import io
from typing import Any
from xml.sax.saxutils import escape, quoteattr

from astrovault.render import render_json
from astrovault.validation_text import require_choice
from astrovault.vocab_vo import VO_FORMATS


def _cell_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return repr(value)
    return str(value)


def _xml_text(value: Any) -> str:
    cleaned = "".join(
        char if char in "\t\n\r" or ord(char) >= 0x20 else "\ufffd" for char in _cell_text(value)
    )
    return escape(cleaned)


def _field(column: dict[str, Any]) -> str:
    attrs = [f"name={quoteattr(str(column['name']))}"]
    attrs.append(f"datatype={quoteattr(str(column['datatype']))}")
    if column["datatype"] == "char":
        attrs.append('arraysize="*"')
    if column.get("unit"):
        attrs.append(f"unit={quoteattr(str(column['unit']))}")
    if column.get("ucd"):
        attrs.append(f"ucd={quoteattr(str(column['ucd']))}")
    description = _xml_text(column.get("description", ""))
    return f"      <FIELD {' '.join(attrs)}><DESCRIPTION>{description}</DESCRIPTION></FIELD>"


def _info_lines(result: dict[str, Any]) -> list[str]:
    lines = [f'    <INFO name="as_of" value={quoteattr(str(result["as_of"]))}/>']
    if result.get("truncated"):
        lines.append('    <INFO name="truncated" value="true"/>')
    if "total" in result:
        lines.append(f'    <INFO name="total" value="{int(result["total"])}"/>')
    return lines


def render_votable(result: dict[str, Any]) -> str:
    """The result as VOTable XML (documented subset, see module doc)."""
    columns: list[dict[str, Any]] = result["columns"]
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<VOTABLE version="1.3" xmlns="http://www.ivoa.net/xml/VOTable/v1.3">',
        f'  <RESOURCE name={quoteattr(str(result["table"]))}>',
        *_info_lines(result),
        f'    <TABLE name={quoteattr(str(result["table"]))}>',
        *(_field(column) for column in columns),
        "      <DATA>",
        "        <TABLEDATA>",
    ]
    for record in result["records"]:
        cells = "".join(f"<TD>{_xml_text(record.get(column['name']))}</TD>" for column in columns)
        lines.append(f"          <TR>{cells}</TR>")
    lines.extend(
        ["        </TABLEDATA>", "      </DATA>", "    </TABLE>", "  </RESOURCE>", "</VOTABLE>"]
    )
    return "\n".join(lines) + "\n"


def render_csv(result: dict[str, Any]) -> str:
    """The result as CSV: header of column names, one row per record."""
    columns: list[dict[str, Any]] = result["columns"]
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow([str(column["name"]) for column in columns])
    for record in result["records"]:
        writer.writerow([_cell_text(record.get(column["name"])) for column in columns])
    return buffer.getvalue()


def render_result(result: dict[str, Any], format_name: str) -> str:
    """Render a VO result in one declared format or refuse the choice."""
    chosen = require_choice(format_name, VO_FORMATS, "format")
    if chosen == "votable":
        return render_votable(result)
    if chosen == "csv":
        return render_csv(result)
    return render_json(result) + "\n"
