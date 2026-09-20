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

Every import returns the same report shape: ``source``, ``format``,
``dry_run``, ``skip_invalid``, ``total``, ``applied``,
``would_apply``, ``failed``, the caller's counters, and
``failures`` — a list of ``{"row", "error", "message"}`` objects
whose row numbers count data rows from one, excluding the CSV
header and blank lines. ``applied`` is what committed;
``would_apply`` is what validated, which is the number that matters
for a dry run or a rolled-back file. The CLI exits 1 whenever
``failed`` is non-zero, in both rollback and skip-invalid modes.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from astrovault.csv_input import parse_csv_rows, read_input_text
from astrovault.errors import AstrovaultError, refuse
from astrovault.store import Store
from astrovault.validation_text import require_actor

INGEST_FORMATS = ("csv", "jsonl")

RowKwargs = Callable[[object], dict[str, object]]
ApplyRow = Callable[[Store, str, dict[str, object]], Mapping[str, int]]


class IngestRollback(Exception):
    """Unwind an ingest transaction carrying its report (shared)."""

    def __init__(self, report: dict[str, object]) -> None:
        self.report = report


def finish_ingest(
    store: Store,
    actor: str,
    report: dict[str, object],
    audit_action: str,
    audit_entity: str,
    source: str,
    *,
    rolled_back: bool,
    **detail: object,
) -> dict[str, object]:
    """Commit-or-rollback tail shared by every bulk import.

    A rolled-back report unwinds its transaction via
    :class:`IngestRollback` (caught by the caller, which returns the
    report); a committed one audits the import in the same
    transaction and returns the report.
    """
    if rolled_back:
        raise IngestRollback(report)
    store.audit(actor, audit_action, audit_entity, source, **detail)
    return report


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


def row_text(row: dict[str, object], field: str) -> str:
    """One required non-empty text field from an ingest row."""
    value = row.get(field)
    if not isinstance(value, str) or not value.strip():
        raise refuse("ingest_row_shape", f"{field} must be non-empty text")
    return value


def row_optional_text(row: dict[str, object], field: str) -> str:
    """One optional text field; absent or blank stays empty."""
    value = row.get(field) or ""
    if not isinstance(value, str):
        raise refuse("ingest_row_shape", f"{field} must be text")
    return value


def row_decimal(row: dict[str, object], field: str) -> str | int | None:
    """One optional decimal-text-or-integer field; blank is absent."""
    value = row.get(field)
    if value is None or value == "":
        return None
    if not isinstance(value, str | int) or isinstance(value, bool):
        raise refuse("ingest_row_shape", f"{field} must be decimal text or an integer")
    return value


def row_exact(row: dict[str, object], field: str) -> int | None:
    """One optional exact-integer field; blank is absent."""
    value = row.get(field)
    if value is None or value == "":
        return None
    if not isinstance(value, int) or isinstance(value, bool):
        raise refuse("ingest_row_shape", f"{field} must be an integer")
    return value


def row_int(row: dict[str, object], field: str, *, default: int | None = None) -> int | None:
    """One integer field, accepting CSV digit text exactly.

    CSV rows carry every field as text, so a digit string converts
    by integer parsing (never float); anything else is a row-shape
    refusal. Absent or blank falls back to ``default``.
    """
    value = row.get(field)
    if value is None or value == "":
        return default
    if isinstance(value, str) and value.lstrip("-").isdigit():
        return int(value)
    if not isinstance(value, int) or isinstance(value, bool):
        raise refuse("ingest_row_shape", f"{field} must be an integer")
    return value


@dataclass(frozen=True)
class IngestSpec:
    """One bulk path's declaration: header, row shape, apply, audit."""

    header: tuple[str, ...]
    row_kwargs: RowKwargs
    apply_row: ApplyRow
    audit_action: str
    audit_entity: str
    counter_names: tuple[str, ...] = ()


def ingester(spec: IngestSpec) -> Callable[..., dict[str, object]]:
    """Bind one ingest declaration to its public import function.

    Callers state only what differs (the spec); the shared signature,
    transaction, savepoint, and report logic live here, so telemetry
    ingest and classification import cannot drift. ``apply_row``
    returns counter increments merged into the report (for example
    ``alerts_opened``); counters read zero when the file rolls back
    or is a dry run, because nothing was applied.
    """

    def ingest(
        store: Store,
        *,
        actor: str,
        path: str,
        input_format: str | None = None,
        skip_invalid: bool = False,
        dry_run: bool = False,
    ) -> dict[str, object]:
        actor = require_actor(actor)
        fmt = resolve_format(path, input_format)
        text = read_input_text(path, "ingest")
        rows = _parse_csv(text, spec.header) if fmt == "csv" else _parse_jsonl(text)
        failures: list[dict[str, object]] = []
        counters: dict[str, int] = dict.fromkeys(spec.counter_names, 0)
        applied = 0
        try:
            with store.transaction():
                for index, raw in enumerate(rows, start=1):
                    try:
                        kwargs = spec.row_kwargs(raw)
                        with store.savepoint():
                            increments = spec.apply_row(store, actor, kwargs)
                        applied += 1
                        for name, increment in increments.items():
                            counters[name] = counters.get(name, 0) + increment
                    except AstrovaultError as error:
                        failures.append(
                            {"row": index, "error": error.code, "message": error.message}
                        )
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
                return finish_ingest(
                    store,
                    actor,
                    report,
                    spec.audit_action,
                    spec.audit_entity,
                    path,
                    rolled_back=rolled_back,
                    applied=applied,
                    failed=len(failures),
                    format=fmt,
                )
        except IngestRollback as rollback:
            return rollback.report

    return ingest
