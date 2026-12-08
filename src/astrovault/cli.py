"""Thin CLI: parse, call the domain, format. No business rules live here.

Exit contract: 0 answered, 1 negative or partial answer, 2 unusable input
or environment. Mutations require an actor from ``--actor`` or the
``ASTROVAULT_ACTOR`` environment variable; the database path comes from
``--db`` or ``ASTROVAULT_DB``. With ``--strict-actors`` (or
``ASTROVAULT_STRICT_ACTORS=1``) a mutation's actor must also be a registered,
active actor holding the command's declared permission group; the first
actor creation bootstraps while the actors table is empty.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
import threading
import time
import traceback
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from astrovault import __version__, actors
from astrovault.cli_agreements import register_agreements
from astrovault.cli_allocation import register_allocation
from astrovault.cli_ao import register_ao
from astrovault.cli_astro import register_astro
from astrovault.cli_astrometry import register_astrometry
from astrovault.cli_billing import register_billing
from astrovault.cli_calibration import register_calibration
from astrovault.cli_data import register_data
from astrovault.cli_engineering import register_engineering
from astrovault.cli_exoplanets import register_exoplanets
from astrovault.cli_facilities import register_facilities
from astrovault.cli_facility_ops import register_facility_ops
from astrovault.cli_grants import register_grants
from astrovault.cli_gw import register_gw
from astrovault.cli_handover import register_handover
from astrovault.cli_laser import register_laser
from astrovault.cli_microlensing import register_microlensing
from astrovault.cli_minor_planets import register_minor_planets
from astrovault.cli_mirrors import register_mirrors
from astrovault.cli_notify import register_notify
from astrovault.cli_observability import register_observability
from astrovault.cli_observing import register_observing
from astrovault.cli_optics import register_optics
from astrovault.cli_people import register_people
from astrovault.cli_photometry import register_photometry
from astrovault.cli_pipeline import register_pipeline
from astrovault.cli_portability import register_portability
from astrovault.cli_preservation import register_preservation
from astrovault.cli_proposals import register_proposals
from astrovault.cli_publications import register_publications
from astrovault.cli_radio import register_radio_hardware
from astrovault.cli_radio_ops import register_radio
from astrovault.cli_registry import register_registry
from astrovault.cli_releases import register_releases
from astrovault.cli_reports import register_reports
from astrovault.cli_safety import register_safety
from astrovault.cli_skymap import register_skymap
from astrovault.cli_spectroscopy import register_spectroscopy
from astrovault.cli_staff import register_staff
from astrovault.cli_surveys import register_surveys
from astrovault.cli_tac import register_tac
from astrovault.cli_telemetry import register_telemetry
from astrovault.cli_visitors import register_visitors
from astrovault.cli_vo import register_vo
from astrovault.error_events import record_error_event
from astrovault.errors import AstrovaultError
from astrovault.health import health
from astrovault.render import render_json, render_report, render_row, render_rows
from astrovault.store import Row, Store
from astrovault.structured_log import (
    LEVELS,
    LogConfig,
    configure_logging,
    log_event,
    logging_enabled,
    resolve_correlation_id,
    resolve_level,
)
from astrovault.validation_text import require_actor

# A handler returns (payload, kind) where kind is "row", "rows", "data",
# "report" (structured payload laid out as text tables), or "text",
# optionally with a third element: the exit code for a negative-but-answered
# result (a degraded health report exits 1 while still printing its payload).
HandlerResult = tuple[Any, str] | tuple[Any, str, int]
Handler = Callable[[Store, argparse.Namespace], HandlerResult]


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="astrovault", description="Operations CLI for research observatory networks."
    )
    parser.add_argument("--db", default=None, help="SQLite database path")
    parser.add_argument("--actor", default=None, help="actor recorded in the audit trail")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of text")
    parser.add_argument(
        "--log-json",
        action="store_true",
        help="log command start/finish as JSON lines on stderr (or ASTROVAULT_LOG_JSON=1)",
    )
    parser.add_argument(
        "--log-level",
        choices=LEVELS,
        default=None,
        help="enable logging at this level (or ASTROVAULT_LOG_LEVEL); "
        "text format unless --log-json",
    )
    parser.add_argument(
        "--log-file",
        default=None,
        help="also append log records to this file (created 0600)",
    )
    parser.add_argument(
        "--correlation-id",
        default=None,
        help="correlation id for this invocation's logs and error events "
        "(default: a fresh uuid4 hex)",
    )
    parser.add_argument(
        "--debug",
        action="store_true",
        help="print a traceback for unexpected internal errors",
    )
    parser.add_argument(
        "--strict-actors",
        action="store_true",
        help="require a registered active actor with the command's permission "
        "group for mutations (or ASTROVAULT_STRICT_ACTORS=1)",
    )
    parser.add_argument("--version", action="version", version=f"astrovault {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    health_parser = subparsers.add_parser("health", help="report version and record counts")
    health_parser.set_defaults(handler=_health, mutating=False, permission="read")

    register_registry(subparsers)
    register_people(subparsers)
    register_proposals(subparsers)
    register_allocation(subparsers)
    register_observing(subparsers)
    register_astro(subparsers)
    register_calibration(subparsers)
    register_data(subparsers)
    register_safety(subparsers)
    register_visitors(subparsers)
    register_billing(subparsers)
    register_portability(subparsers)
    register_reports(subparsers)
    register_staff(subparsers)
    register_handover(subparsers)
    register_pipeline(subparsers)
    register_notify(subparsers)
    register_tac(subparsers)
    register_telemetry(subparsers)
    register_engineering(subparsers)
    register_surveys(subparsers)
    register_grants(subparsers)
    register_agreements(subparsers)
    register_releases(subparsers)
    register_preservation(subparsers)
    register_facilities(subparsers)
    register_facility_ops(subparsers)
    register_mirrors(subparsers)
    register_optics(subparsers)
    register_publications(subparsers)
    register_observability(subparsers)
    register_vo(subparsers)
    register_exoplanets(subparsers)
    register_spectroscopy(subparsers)
    register_photometry(subparsers)
    register_astrometry(subparsers)
    register_minor_planets(subparsers)
    register_microlensing(subparsers)
    register_radio_hardware(subparsers)
    register_radio(subparsers)
    register_ao(subparsers)
    register_laser(subparsers)
    register_gw(subparsers)
    register_skymap(subparsers)
    return parser


# Building the parser registers hundreds of commands (~0.1s); a process
# that invokes main() repeatedly (tests, embeddings) must not pay it per
# command. The cached parser is only ever parsed through, under a lock,
# so concurrent main() calls cannot interleave argparse internals;
# build_parser() itself still returns a fresh parser for inspection.
_PARSER: argparse.ArgumentParser | None = None
_PARSER_LOCK = threading.Lock()


def _cached_parser() -> argparse.ArgumentParser:
    global _PARSER
    if _PARSER is None:
        _PARSER = build_parser()
    return _PARSER


def _health(store: Store, args: argparse.Namespace) -> HandlerResult:
    report = health(store)
    return report, "report", 0 if report["status"] == "ok" else 1


def _emit(payload: Any, kind: str, as_json: bool) -> None:
    if as_json:
        if kind == "rows":
            rows, total = payload
            print(render_json({"records": rows, "total": total}))
        else:
            print(render_json(payload))
        return
    if kind == "text":
        print(payload, end="" if str(payload).endswith("\n") else "\n")
    elif kind == "row":
        row: Row = payload
        print(render_row(row))
    elif kind == "rows":
        rows, total = payload
        print(render_rows(rows, total))
    elif kind == "report":
        print(render_report(payload))
    else:
        print(render_json(payload))


def main(argv: Sequence[str] | None = None) -> int:
    with _PARSER_LOCK:
        args = _cached_parser().parse_args(argv)
    db_path = args.db or os.environ.get("ASTROVAULT_DB") or "astrovault.db"
    handler: Handler = args.handler
    command = args.command
    action = getattr(args, "action", None)
    if action:
        command = f"{command} {action}"
    args.command_name = command
    # A refused correlation override still records under a generated id;
    # the operator's invalid value is never stored as an identifier.
    try:
        correlation_id = resolve_correlation_id(args.correlation_id)
    except AstrovaultError as error:
        args.correlation_id = resolve_correlation_id(None)
        _record_error(args, db_path, error.code, error.exit_code, error.message)
        print(f"error [{error.code}]: {error.message}", file=sys.stderr)
        return error.exit_code
    args.correlation_id = correlation_id
    try:
        level = resolve_level(args.log_level)
    except AstrovaultError as error:
        _record_error(args, db_path, error.code, error.exit_code, error.message)
        print(f"error [{error.code}]: {error.message}", file=sys.stderr)
        return error.exit_code
    json_logs = logging_enabled(bool(args.log_json))
    actor = (args.actor or os.environ.get("ASTROVAULT_ACTOR") or "").strip() or None
    config = LogConfig(
        level=level or "info",
        json_format=json_logs,
        correlation_id=correlation_id,
        command=command,
        actor=actor,
        db_name=Path(db_path).name,
        log_file=args.log_file,
        enabled=json_logs or level is not None or bool(args.log_file),
    )
    started = time.monotonic()
    try:
        with configure_logging(config):
            log_event(
                "command_parsed",
                level="debug",
                mutating=bool(args.mutating),
                permission=str(args.permission),
            )
            log_event("command_start")
            exit_code = _run(args, db_path, handler)
            duration_ms = round((time.monotonic() - started) * 1000, 3)
            log_event("command_finish", exit_code=exit_code, duration_ms=duration_ms)
    except AstrovaultError as error:
        # Only log-file setup can raise here; _run handles its own errors.
        _record_error(args, db_path, error.code, error.exit_code, error.message)
        print(f"error [{error.code}]: {error.message}", file=sys.stderr)
        return error.exit_code
    return exit_code


def _strict_actors(args: argparse.Namespace) -> bool:
    return bool(args.strict_actors) or os.environ.get("ASTROVAULT_STRICT_ACTORS") in (
        "1",
        "true",
        "yes",
    )


def _authorize(store: Store, args: argparse.Namespace) -> None:
    # Bootstrap: nobody exists to authorise the first actor creation.
    bootstrap = args.command == "actor" and getattr(args, "action", None) == "create"
    if bootstrap and actors.actors_empty(store):
        return
    actors.authorize(store, args.actor, args.permission)


def _record_error(
    args: argparse.Namespace, db_path: str, code: str, exit_code: int, message: str
) -> None:
    """Best-effort ledger write; failure notes itself, never masks the error."""
    try:
        with Store(db_path) as store:
            record_error_event(
                store,
                correlation_id=args.correlation_id,
                command=args.command_name,
                error_code=code,
                exit_code=exit_code,
                message=message,
                actor=(args.actor or os.environ.get("ASTROVAULT_ACTOR") or "").strip() or None,
            )
    except Exception as recording_error:  # the original error stands regardless
        print(
            f"note: could not record error event [{code}]: {recording_error}",
            file=sys.stderr,
        )


def _run(args: argparse.Namespace, db_path: str, handler: Handler) -> int:
    try:
        if args.mutating:
            args.actor = require_actor(args.actor or os.environ.get("ASTROVAULT_ACTOR"))
        with Store(db_path) as store:
            if args.mutating and _strict_actors(args):
                _authorize(store, args)
            result = handler(store, args)
            payload, kind = result[0], result[1]
            exit_code = result[2] if len(result) > 2 else 0
    except AstrovaultError as error:
        log_event("command_error", level="error", error_code=error.code, exit_code=error.exit_code)
        _record_error(args, db_path, error.code, error.exit_code, error.message)
        if args.json:
            print(render_json(error.as_dict()), file=sys.stderr)
        else:
            print(f"error [{error.code}]: {error.message}", file=sys.stderr)
        return error.exit_code
    except (OSError, sqlite3.Error) as error:
        log_event("command_error", level="error", error_code="environment_error", exit_code=2)
        _record_error(args, db_path, "environment_error", 2, str(error))
        print(f"error [environment_error]: {error}", file=sys.stderr)
        return 2
    except Exception as error:
        log_event("command_error", level="error", error_code="internal_error", exit_code=2)
        _record_error(args, db_path, "internal_error", 2, f"{type(error).__name__}: {error}")
        print(
            f"error [internal_error]: unexpected {type(error).__name__}: {error} "
            f"(correlation_id={args.correlation_id})",
            file=sys.stderr,
        )
        if args.debug:
            traceback.print_exc()
        return 2
    _emit(payload, kind, bool(args.json))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
