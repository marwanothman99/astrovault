"""CLI declarations for observability: the ``errors`` command group."""

from __future__ import annotations

from typing import Any

from astrovault import cli_common as cc
from astrovault.error_events import (
    error_event_summary,
    list_error_events,
    prune_error_events,
    show_error_event,
)


def register_observability(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "errors",
        "local error tracking ledger",
        cc.read_command(
            "list",
            "list recorded errors, newest first",
            list_error_events,
            (
                *cc.LIMIT_OFFSET_ARGS,
                cc.opt("--error-code", "error_code"),
            ),
            kind="rows",
        ),
        cc.row_command("show", "show one recorded error", show_error_event, (cc.ID,)),
        cc.read_command(
            "summary",
            "error totals grouped by code and exit code",
            error_event_summary,
        ),
        cc.mutate_report(
            "prune",
            "delete recorded errors older than a retention horizon",
            prune_error_events,
            (cc.int_arg("--older-than-days", dest="older_than_days", required=True),),
        ),
        permission="admin",
    )
