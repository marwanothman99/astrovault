"""Shared file/CSV input for bundle import and telemetry ingest.

Both bulk paths read UTF-8 text from a path or stdin (``-``) and parse
CSV with the same envelope errors; only the error-code prefix and the
expected header differ. Row-level problems are the caller's business:
this module raises only envelope failures (exit 2).
"""

from __future__ import annotations

import csv
import io
import sys
from pathlib import Path

from astrovault.errors import refuse, unusable


def read_input_text(path: str, label: str) -> str:
    """Read ``path`` (or stdin for ``-``) as UTF-8 text."""
    if path == "-":
        return sys.stdin.read()
    try:
        return Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise unusable(f"{label}_unreadable", f"cannot read {label} file {path}: {exc}") from exc
    except UnicodeDecodeError as exc:
        raise refuse(f"{label}_not_text", f"{label} file is not UTF-8 text: {path}") from exc


def parse_csv_rows(text: str) -> list[list[str]]:
    """Parse CSV text into rows; envelope errors are typed refusals."""
    try:
        rows = list(csv.reader(io.StringIO(text, newline="")))
    except csv.Error as exc:
        raise refuse("malformed_csv", f"malformed CSV: {exc}") from exc
    if not rows:
        raise refuse("csv_empty", "CSV file is empty (no header row)")
    return rows
