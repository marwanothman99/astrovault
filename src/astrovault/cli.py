"""Thin CLI: parse, call the domain, format. No business rules live here.

Exit contract: 0 answered, 1 negative or partial answer, 2 unusable input
or environment. Mutations require an actor from ``--actor`` or the
``ASTROVAULT_ACTOR`` environment variable; the database path comes from
``--db`` or ``ASTROVAULT_DB``.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from collections.abc import Callable, Sequence
from typing import Any

from astrovault import __version__
from astrovault.cli_allocation import register_allocation
from astrovault.cli_people import register_people
from astrovault.cli_proposals import register_proposals
from astrovault.cli_registry import register_registry
from astrovault.errors import AstrovaultError
from astrovault.health import health
from astrovault.render import render_json, render_row, render_rows
from astrovault.store import Row, Store
from astrovault.validation import require_actor

# A handler returns (payload, kind) where kind is "row", "rows", or "data".
Handler = Callable[[Store, argparse.Namespace], tuple[Any, str]]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="astrovault",
        description="Operations CLI for research observatory networks.",
    )
    parser.add_argument("--db", default=None, help="SQLite database path")
    parser.add_argument("--actor", default=None, help="actor recorded in the audit trail")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of text")
    parser.add_argument("--version", action="version", version=f"astrovault {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    health_parser = subparsers.add_parser("health", help="report version and record counts")
    health_parser.set_defaults(handler=_health, mutating=False)

    register_registry(subparsers)
    register_people(subparsers)
    register_proposals(subparsers)
    register_allocation(subparsers)
    return parser


def _health(store: Store, args: argparse.Namespace) -> tuple[Any, str]:
    return health(store), "data"


def _emit(payload: Any, kind: str, as_json: bool) -> None:
    if as_json:
        if kind == "rows":
            rows, total = payload
            print(render_json({"records": rows, "total": total}))
        else:
            print(render_json(payload))
        return
    if kind == "row":
        row: Row = payload
        print(render_row(row))
    elif kind == "rows":
        rows, total = payload
        print(render_rows(rows, total))
    else:
        print(render_json(payload))


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    db_path = args.db or os.environ.get("ASTROVAULT_DB") or "astrovault.db"
    handler: Handler = args.handler
    try:
        if args.mutating:
            args.actor = require_actor(args.actor or os.environ.get("ASTROVAULT_ACTOR"))
        with Store(db_path) as store:
            payload, kind = handler(store, args)
    except AstrovaultError as error:
        if args.json:
            print(render_json(error.as_dict()), file=sys.stderr)
        else:
            print(f"error [{error.code}]: {error.message}", file=sys.stderr)
        return error.exit_code
    except (OSError, sqlite3.Error) as error:
        print(f"error [environment_error]: {error}", file=sys.stderr)
        return 2
    _emit(payload, kind, bool(args.json))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
