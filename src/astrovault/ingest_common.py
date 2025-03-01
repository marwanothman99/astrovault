"""Shared bulk-ingest semantics for CSV / JSON-lines files.

Telemetry ingest and classification import share one contract: one
transaction for the whole file, one savepoint per row, so a bad row
never poisons its neighbours. By default any row failure rolls the
whole file back (exit 1, full row report); ``skip_invalid`` commits
the valid rows and reports the skipped ones (exit 1, partial);
``dry_run`` validates and reports would-apply counts, then rolls
back either way. Envelope problems — unreadable file, unknown
format, wrong CSV header, malformed CSV — are exit 2 before any row
is attempted; a malformed JSON *line* is a row error, like any other
bad row. Each caller declares its CSV header, validates one row's
shape into domain kwargs, and applies one row through the ordinary
single-record path, so bulk and single writes cannot drift.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping

from astrovault import validation as v
from astrovault.csv_input import parse_csv_rows, read_input_text
from astrovault.errors import AstrovaultError, refuse
from astrovault.store import Store

INGEST_FORMATS = ("csv", "jsonl")

RowKwargs = Callable[[object], dict[str, object]]
ApplyRow = Callable[[Store, str, dict[str, object]], Mapping[str, int]]


class _Rollback(Exception):
    """Internal: unwind the ingest transaction carrying the report."""

    def __init__(self, report: dict[str, object]) -> None:
        self.report = report


def resolve_format(path: str, input_format: str | None) -> str:
    """Explicit format, else inferred from the path suffix."""
    fmt = input_format
    if fmt is None:
        fmt = (
            "csv"
            if path.endswith(".csv")
            else "jsonl"
            if path.endswith((".jsonl", ".ndjson"))
            else None
        )
    if fmt not in INGEST_FORMATS:
        raise refuse(
            "invalid_format",
            f"format must be csv or jsonl (pass --format or use a .csv/.jsonl path): {path!r}",
        )
    return fmt


def _parse_csv(text: str, header: tuple[str, ...]) -> list[object]:
    rows = parse_csv_rows(text)
    if tuple(rows[0]) != header:
        raise refuse("csv_header_mismatch", f"CSV header must be exactly: {','.join(header)}")
    parsed: list[object] = []
    for cells in rows[1:]:
        if not cells or all(not cell.strip() for cell in cells):
            continue
        if len(cells) != len(header):
            parsed.append(
                {
                    "__error__": (
                        "csv_row_arity",
                        f"row has {len(cells)} cells, expected {len(header)}",
                    )
                }
            )
            continue
        parsed.append(dict(zip(header, (cell.strip() for cell in cells), strict=True)))
    return parsed


def _parse_jsonl(text: str) -> list[object]:
    parsed: list[object] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        try:
            parsed.append(json.loads(line))
        except json.JSONDecodeError as exc:
            parsed.append({"__error__": ("malformed_json_line", f"malformed JSON line: {exc}")})
    return parsed


def check_row_fields(raw: object, allowed: frozenset[str]) -> dict[str, object]:
    """One parsed row as a dict with only declared fields, or refuse."""
    if not isinstance(raw, dict):
        raise refuse("ingest_row_not_object", "each ingest row must be an object")
    if "__error__" in raw:
        code, message = raw["__error__"]
        raise refuse(str(code), str(message))
    unknown = sorted(set(raw) - allowed)
    if unknown:
        raise refuse("ingest_row_unknown_field", f"unknown field(s): {', '.join(unknown)}")
    return raw


def run_ingest(
    store: Store,
    *,
    actor: str,
    path: str,
    header: tuple[str, ...],
    row_kwargs: RowKwargs,
    apply_row: ApplyRow,
    audit_action: str,
    audit_entity: str,
    counter_names: tuple[str, ...] = (),
    input_format: str | None = None,
    skip_invalid: bool = False,
    dry_run: bool = False,
) -> dict[str, object]:
    """Ingest one file; returns the row report (CLI exits 1 on failures).

    ``apply_row`` returns counter increments merged into the report
    (for example ``alerts_opened``); counters read zero when the file
    rolls back or is a dry run, because nothing was applied.
    """
    actor = v.require_actor(actor)
    fmt = resolve_format(path, input_format)
    text = read_input_text(path, "ingest")
    rows = _parse_csv(text, header) if fmt == "csv" else _parse_jsonl(text)
    failures: list[dict[str, object]] = []
    counters: dict[str, int] = dict.fromkeys(counter_names, 0)
    applied = 0
    try:
        with store.transaction():
            for index, raw in enumerate(rows, start=1):
                try:
                    kwargs = row_kwargs(raw)
                    with store.savepoint():
                        increments = apply_row(store, actor, kwargs)
                    applied += 1
                    for name, increment in increments.items():
                        counters[name] = counters.get(name, 0) + increment
                except AstrovaultError as error:
                    failures.append({"row": index, "error": error.code, "message": error.message})
            rolled_back = dry_run or (bool(failures) and not skip_invalid)
            report: dict[str, object] = {
                "source": path,
                "format": fmt,
                "dry_run": dry_run,
                "skip_invalid": skip_invalid,
                "total": len(rows),
                "applied": 0 if rolled_back else applied,
                "would_apply": applied,
                "failed": len(failures),
                **{name: 0 if rolled_back else count for name, count in counters.items()},
                "failures": failures,
            }
            if rolled_back:
                raise _Rollback(report)
            store.audit(
                actor,
                audit_action,
                audit_entity,
                path,
                applied=applied,
                failed=len(failures),
                format=fmt,
            )
            return report
    except _Rollback as rollback:
        return rollback.report
