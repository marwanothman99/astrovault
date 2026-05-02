"""CLI declarations for Virtual Observatory data access: ``vo``.

Reads (tables, columns, cone, query, list/show saved) need no
actor, though a given actor widens saved-query visibility to their
private queries. Saving, updating, deleting, and running saved
queries mutate (run bookkeeping included) and need an actor with
``registry-write`` in strict mode. Query/cone/run results print as
a report by default, as VOTable/CSV/JSON text with ``--format``,
or to an atomic ``--output`` file with a summary row; a truncated
query result exits 1 in every shape.
"""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault.metrics_prometheus import write_text_atomic
from astrovault.store import Store
from astrovault.vo_catalogue import list_columns, list_tables
from astrovault.vo_cone import cone_search
from astrovault.vo_export import render_result
from astrovault.vo_query import execute_query
from astrovault.vo_saved import (
    create_saved_query,
    delete_saved_query,
    get_saved_query,
    list_saved_queries,
    run_saved_query,
    update_saved_query,
)
from astrovault.vocab_vo import VO_DEFAULT_MAX_ROWS, VO_FORMATS, VO_VISIBILITIES

_FORMAT_ARG = ca.choice("--format", VO_FORMATS)
_OUTPUT_ARG = ca.opt("--output")
_AS_OF_ARG = ca.opt("--as-of", "as_of")
_MAX_ROWS_ARG = ca.arg("--max-rows", type=int, default=VO_DEFAULT_MAX_ROWS)


def _actor_of(namespace: argparse.Namespace) -> str | None:
    actor = namespace.actor
    return str(actor) if actor else None


def _emit_result(
    result: dict[str, Any], format_name: str | None, output: str | None
) -> tuple[Any, str, int]:
    """One result in the asked shape; truncation exits 1 throughout."""
    exit_code = 1 if result.get("truncated") else 0
    if format_name is None and output is None:
        return result, "report", exit_code
    chosen = format_name or "json"
    text = render_result(result, chosen)
    if output:
        written = write_text_atomic(output, text)
        summary = {
            "format": chosen,
            "output": Path(output).name,
            "bytes": written,
            "row_count": result.get("row_count", len(result.get("records", []))),
            "truncated": bool(result.get("truncated")),
        }
        return summary, "row", exit_code
    return text, "text", exit_code


def _cone(
    store: Store,
    *,
    ra_deg: float,
    dec_deg: float,
    radius_deg: float,
    limit: int,
    offset: int,
    as_of: str | None,
    format: str | None,
    output: str | None,
) -> tuple[Any, str, int]:
    result = cone_search(
        store,
        ra_deg=ra_deg,
        dec_deg=dec_deg,
        radius_deg=radius_deg,
        limit=limit,
        offset=offset,
        as_of=as_of,
    )
    return _emit_result(result, format, output)


def _query(
    store: Store,
    *,
    adql: str,
    as_of: str | None,
    max_rows: int,
    format: str | None,
    output: str | None,
) -> tuple[Any, str, int]:
    result = execute_query(store, adql, as_of=as_of, max_rows=max_rows)
    return _emit_result(result, format, output)


def _run_saved(
    store: Store,
    *,
    actor: str,
    code: str,
    as_of: str | None,
    max_rows: int,
    format: str | None,
    output: str | None,
) -> tuple[Any, str, int]:
    result = run_saved_query(store, actor=actor, code=code, as_of=as_of, max_rows=max_rows)
    return _emit_result(result, format, output)


def register_vo(subparsers: Any) -> None:
    cg.add_group(
        subparsers,
        "vo",
        "Virtual Observatory catalogue, cone search, ADQL, saved queries",
        cmd.read_command(
            "tables",
            "list queryable VO tables with visible row counts",
            list_tables,
            (_AS_OF_ARG,),
            kind="rows",
        ),
        cmd.read_command(
            "columns",
            "list column specs of one VO table",
            list_columns,
            (ca.arg("table"),),
            kind="rows",
        ),
        cmd.read_command(
            "cone",
            "cone search active targets by centre and radius",
            _cone,
            (
                ca.req("--ra", "ra_deg", type=float),
                ca.req("--dec", "dec_deg", type=float),
                ca.req("--radius-deg", "radius_deg", type=float),
                *ca.LIMIT_OFFSET_ARGS,
                _AS_OF_ARG,
                _FORMAT_ARG,
                _OUTPUT_ARG,
            ),
            raw_result=True,
        ),
        cmd.read_command(
            "query",
            "run one ADQL subset query (exit 1 when truncated)",
            _query,
            (ca.arg("adql"), _AS_OF_ARG, _MAX_ROWS_ARG, _FORMAT_ARG, _OUTPUT_ARG),
            raw_result=True,
        ),
        cmd.mutate(
            "save-query",
            "save a validated ADQL query under a code",
            create_saved_query,
            (
                ca.CODE,
                ca.NAME,
                ca.req("--adql"),
                ca.arg("--visibility", choices=VO_VISIBILITIES, default="private"),
                ca.NOTES,
            ),
        ),
        cmd.read_command(
            "list-queries",
            "list saved queries visible to the actor",
            list_saved_queries,
            (
                *ca.LIMIT_OFFSET_ARGS,
                ca.choice("--visibility", VO_VISIBILITIES),
                ca.opt("--owner", "owner_actor"),
            ),
            kind="rows",
            derived={"actor": _actor_of},
        ),
        cmd.row_command(
            "show-query",
            "show one saved query visible to the actor",
            get_saved_query,
            (ca.CODE,),
            derived={"actor": _actor_of},
        ),
        cmd.mutate(
            "update-query",
            "update a saved query you own (ADQL revalidated)",
            update_saved_query,
            (
                ca.CODE,
                ca.opt("--name"),
                ca.opt("--adql"),
                ca.choice("--visibility", VO_VISIBILITIES),
                ca.opt("--notes"),
            ),
        ),
        cmd.mutate(
            "delete-query",
            "delete a saved query you own",
            delete_saved_query,
            (ca.CODE,),
        ),
        cmd.mutate(
            "run-saved",
            "run a saved query, recording the run (exit 1 when truncated)",
            _run_saved,
            (ca.CODE, _AS_OF_ARG, _MAX_ROWS_ARG, _FORMAT_ARG, _OUTPUT_ARG),
            raw_result=True,
        ),
        permission="registry-write",
    )
