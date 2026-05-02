"""CLI declarations for observability: ``metrics`` and ``errors``."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault.error_events import (
    error_event_summary,
    list_error_events,
    prune_error_events,
    show_error_event,
)
from astrovault.metrics import metrics
from astrovault.metrics_prometheus import render_prometheus, write_text_atomic
from astrovault.render import render_json, render_report
from astrovault.store import Store


def _metrics(store: Store, args: argparse.Namespace) -> tuple[Any, str]:
    """Metrics in the asked format, to stdout or an atomic output file.

    No ``--format`` preserves the original behaviour exactly (report
    text, or JSON under the global ``--json``). ``--format json``
    always emits JSON; ``--format prometheus`` emits the text
    exposition. ``--output`` writes any of them atomically and
    answers with a small summary row instead of the payload.
    """
    output = args.output
    if args.format == "prometheus":
        text = render_prometheus(store)
        if output:
            written = write_text_atomic(output, text)
            return {"format": "prometheus", "output": Path(output).name, "bytes": written}, "row"
        return text, "text"
    payload = metrics(store)
    if args.format == "json":
        if output:
            written = write_text_atomic(output, render_json(payload) + "\n")
            return {"format": "json", "output": Path(output).name, "bytes": written}, "row"
        return render_json(payload), "text"
    if output:
        text = render_json(payload) + "\n" if args.json else render_report(payload) + "\n"
        written = write_text_atomic(output, text)
        return {
            "format": "json" if args.json else "text",
            "output": Path(output).name,
            "bytes": written,
        }, "row"
    return payload, "report"


def register_observability(subparsers: Any) -> None:
    metrics_parser = subparsers.add_parser(
        "metrics", help="record counts by status for the main entities"
    )
    metrics_parser.add_argument(
        "--format",
        choices=("json", "prometheus"),
        default=None,
        help="output format (default: report text, or JSON with --json)",
    )
    metrics_parser.add_argument(
        "--output",
        default=None,
        help="write the exposition to this file atomically instead of stdout",
    )
    metrics_parser.set_defaults(handler=_metrics, mutating=False, permission="read")
    cg.add_group(
        subparsers,
        "errors",
        "local error tracking ledger",
        cmd.read_command(
            "list",
            "list recorded errors, newest first",
            list_error_events,
            (
                *ca.LIMIT_OFFSET_ARGS,
                ca.opt("--error-code", "error_code"),
            ),
            kind="rows",
        ),
        cmd.row_command("show", "show one recorded error", show_error_event, (ca.ID,)),
        cmd.read_command(
            "summary",
            "error totals grouped by code and exit code",
            error_event_summary,
        ),
        cmd.mutate_report(
            "prune",
            "delete recorded errors older than a retention horizon",
            prune_error_events,
            (ca.int_arg("--older-than-days", dest="older_than_days", required=True),),
        ),
        permission="admin",
    )
