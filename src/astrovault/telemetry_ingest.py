"""Bulk telemetry ingest from CSV or JSON-lines files.

Semantics mirror bundle import: one transaction for the whole file,
one savepoint per row, so a bad row never poisons its neighbours. By
default any row failure rolls the whole file back (exit 1, full row
report); ``skip_invalid`` commits the valid rows and reports the
skipped ones (exit 1, partial); ``dry_run`` validates and reports
would-apply counts, then rolls back either way. Envelope problems —
unreadable file, unknown format, wrong CSV header, malformed JSON
structure — are exit 2 before any row is attempted; a malformed JSON
*line* is a row error, like any other bad row.

CSV header is exactly ``channel,recorded_at,value,quality`` (quality
may be blank for ``good``). JSON lines are objects with ``channel``,
``recorded_at``, ``value`` (decimal text or integer) or
``value_milli``, and optional ``quality``. Values go through the same
single-reading path, so range refusal, quality flagging, and alert
dedupe apply identically.
"""

from __future__ import annotations

import json

from astrovault import telemetry
from astrovault import validation as v
from astrovault.csv_input import parse_csv_rows, read_input_text
from astrovault.errors import AstrovaultError, refuse
from astrovault.store import Store

CSV_HEADER = ("channel", "recorded_at", "value", "quality")
INGEST_FORMATS = ("csv", "jsonl")


class _Rollback(Exception):
    """Internal: unwind the ingest transaction carrying the report."""

    def __init__(self, report: dict[str, object]) -> None:
        self.report = report


def _parse_csv(text: str) -> list[object]:
    rows = parse_csv_rows(text)
    if tuple(rows[0]) != CSV_HEADER:
        raise refuse("csv_header_mismatch", f"CSV header must be exactly: {','.join(CSV_HEADER)}")
    parsed: list[object] = []
    for cells in rows[1:]:
        if not cells or all(not cell.strip() for cell in cells):
            continue
        if len(cells) != len(CSV_HEADER):
            parsed.append(
                {"__error__": ("csv_row_arity", f"row has {len(cells)} cells, expected 4")}
            )
            continue
        channel, recorded_at, value, quality = (cell.strip() for cell in cells)
        parsed.append(
            {
                "channel": channel,
                "recorded_at": recorded_at,
                "value": value,
                "quality": quality or "good",
            }
        )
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


def _row_kwargs(raw: object) -> dict[str, object]:
    """Validate one parsed row's shape into record_reading kwargs."""
    if not isinstance(raw, dict):
        raise refuse("ingest_row_not_object", "each ingest row must be an object")
    if "__error__" in raw:
        code, message = raw["__error__"]
        raise refuse(str(code), str(message))
    unknown = sorted(set(raw) - {"channel", "recorded_at", "value", "value_milli", "quality"})
    if unknown:
        raise refuse("ingest_row_unknown_field", f"unknown field(s): {', '.join(unknown)}")
    channel = raw.get("channel")
    recorded_at = raw.get("recorded_at")
    if not isinstance(channel, str) or not isinstance(recorded_at, str):
        raise refuse("ingest_row_shape", "channel and recorded_at must be text")
    value = raw.get("value")
    if value is not None and not isinstance(value, str | int):
        raise refuse("ingest_row_shape", "value must be decimal text or an integer")
    value_milli = raw.get("value_milli")
    if value_milli is not None and not isinstance(value_milli, int):
        raise refuse("ingest_row_shape", "value_milli must be an integer")
    quality = raw.get("quality", "good")
    if not isinstance(quality, str):
        raise refuse("ingest_row_shape", "quality must be text")
    return {
        "channel_code": channel,
        "recorded_at": recorded_at,
        "value": value,
        "value_milli": value_milli,
        "quality": quality,
    }


def ingest_readings(
    store: Store,
    *,
    actor: str,
    path: str,
    input_format: str | None = None,
    skip_invalid: bool = False,
    dry_run: bool = False,
) -> dict[str, object]:
    """Ingest one file; returns the row report (CLI exits 1 on failures)."""
    actor = v.require_actor(actor)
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
    text = read_input_text(path, "ingest")
    rows = _parse_csv(text) if fmt == "csv" else _parse_jsonl(text)
    failures: list[dict[str, object]] = []
    applied = alerts_opened = 0
    try:
        with store.transaction():
            for index, raw in enumerate(rows, start=1):
                try:
                    kwargs = _row_kwargs(raw)
                    with store.savepoint():
                        result = telemetry.record_reading(
                            store,
                            actor=actor,
                            **kwargs,  # type: ignore[arg-type]
                        )
                    applied += 1
                    alerts_opened += 1 if result["alert_created"] else 0
                except AstrovaultError as error:
                    failures.append({"row": index, "error": error.code, "message": error.message})
            report: dict[str, object] = {
                "source": path,
                "format": fmt,
                "dry_run": dry_run,
                "skip_invalid": skip_invalid,
                "total": len(rows),
                "applied": 0 if (dry_run or (failures and not skip_invalid)) else applied,
                "would_apply": applied,
                "failed": len(failures),
                "alerts_opened": alerts_opened
                if not (dry_run or (failures and not skip_invalid))
                else 0,
                "failures": failures,
            }
            if dry_run or (failures and not skip_invalid):
                raise _Rollback(report)
            store.audit(
                actor,
                "telemetry.ingest",
                "telemetry_ingest",
                path,
                applied=applied,
                failed=len(failures),
                format=fmt,
            )
            return report
    except _Rollback as rollback:
        return rollback.report
