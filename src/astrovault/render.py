"""Formatting only: turn domain rows and reports into text or JSON.

Renderers never derive domain facts; they present what the domain layer
already decided. One shared table renderer backs every list and every
report section, so column alignment, empty results, and the
``showing X of Y`` footer read the same everywhere instead of each
command formatting its own ad-hoc blocks.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from astrovault.store import Row


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Mapping | list | tuple):
        return json.dumps(value, sort_keys=True, default=str)
    return str(value).replace("\n", " ")


def render_table(rows: Sequence[Mapping[str, Any]]) -> str:
    """Aligned plain-text table; columns in first-seen order across rows."""
    if not rows:
        return "(no records)"
    columns: list[str] = []
    for row in rows:
        for key in row:
            if key not in columns:
                columns.append(key)
    cells = [[_cell(row.get(column)) for column in columns] for row in rows]
    widths = [
        max(len(column), *(len(row[index]) for row in cells))
        for index, column in enumerate(columns)
    ]
    lines = [
        "  ".join(column.ljust(widths[index]) for index, column in enumerate(columns)).rstrip(),
        "  ".join("-" * width for width in widths),
    ]
    lines.extend(
        "  ".join(cell.ljust(widths[index]) for index, cell in enumerate(row)).rstrip()
        for row in cells
    )
    return "\n".join(lines)


def render_row(row: Row) -> str:
    return "\n".join(f"{key}: {_cell(row[key])}" for key in sorted(row))


def render_rows(rows: list[Row], total: int) -> str:
    if not rows:
        return f"no records (total {total})"
    return render_table(rows) + f"\nshowing {len(rows)} of {total}"


def _is_section(value: Any) -> bool:
    """A report section: paged aggregate records plus their total."""
    return (
        isinstance(value, Mapping)
        and isinstance(value.get("records"), list)
        and isinstance(value.get("total"), int)
    )


def _render_value(value: Any, indent: str) -> list[str]:
    if _is_section(value):
        records = value["records"]
        lines = [indent + line for line in render_table(records).splitlines()]
        lines.append(f"{indent}showing {len(records)} of {value['total']}")
        return lines
    if isinstance(value, Mapping):
        if not value:
            return [f"{indent}(none)"]
        nested: list[str] = []
        for key in value:
            nested.extend(_render_entry(str(key), value[key], indent))
        return nested
    if isinstance(value, list):
        if not value:
            return [f"{indent}(none)"]
        if all(isinstance(item, Mapping) for item in value):
            return [indent + line for line in render_table(value).splitlines()]
        return [f"{indent}- {_cell(item)}" for item in value]
    return [f"{indent}{_cell(value)}"]


def _render_entry(key: str, value: Any, indent: str) -> list[str]:
    if isinstance(value, Mapping | list):
        return [f"{indent}{key}:", *_render_value(value, indent + "  ")]
    return [f"{indent}{key}: {_cell(value)}"]


def render_report(payload: Mapping[str, Any]) -> str:
    """Text form of a structured report: headings, tables, scalar facts.

    The JSON form is the same payload untouched; this only lays it out.
    Sections (``records``/``total``) become tables with the shared footer,
    nested mappings become indented ``key: value`` blocks, and lists of
    mappings become tables.
    """
    lines: list[str] = []
    for key, value in payload.items():
        lines.extend(_render_entry(str(key), value, ""))
    return "\n".join(lines) if lines else "(empty report)"


def render_json(payload: Any) -> str:
    return json.dumps(payload, indent=2, sort_keys=True, default=str)
