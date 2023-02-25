"""Formatting only: turn domain rows into text or JSON-ready values.

Renderers never derive domain facts; they present what the domain layer
already decided.
"""

from __future__ import annotations

import json
from typing import Any

from astrovault.store import Row


def render_row(row: Row) -> str:
    lines = []
    for key in sorted(row):
        value = row[key]
        lines.append(f"{key}: {'' if value is None else value}")
    return "\n".join(lines)


def render_rows(rows: list[Row], total: int) -> str:
    if not rows:
        return f"no records (total {total})"
    blocks = [render_row(row) for row in rows]
    return "\n---\n".join(blocks) + f"\nshowing {len(rows)} of {total}"


def render_json(payload: Any) -> str:
    return json.dumps(payload, indent=2, sort_keys=True, default=str)
