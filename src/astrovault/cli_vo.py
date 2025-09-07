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

from astrovault import cli_common as cc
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

_FORMAT_ARG = cc.choice("--format", VO_FORMATS)
_OUTPUT_ARG = cc.opt("--output")
_AS_OF_ARG = cc.opt("--as-of", "as_of")
_MAX_ROWS_ARG = cc.arg("--max-rows", type=int, default=VO_DEFAULT_MAX_ROWS)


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
    cc.add_group(
        subparsers,
        "vo",
        "Virtual Observatory catalogue, cone search, ADQL, saved queries",
        cc.read_command(
            "tables",
            "list queryable VO tables with visible row counts",
            list_tables,
            (_AS_OF_ARG,),
            kind="rows",
        ),
        cc.read_command(
            "columns",
            "list column specs of one VO table",
            list_columns,
            (cc.arg("table"),),
            kind="rows",
        ),
        cc.read_command(
            "cone",
            "cone search active targets by centre and radius",
            _cone,
            (
                cc.req("--ra", "ra_deg", type=float),
                cc.req("--dec", "dec_deg", type=float),
                cc.req("--radius-deg", "radius_deg", type=float),
                *cc.LIMIT_OFFSET_ARGS,
                _AS_OF_ARG,
                _FORMAT_ARG,
                _OUTPUT_ARG,
            ),
            raw_result=True,
        ),
        cc.read_command(
            "query",
            "run one ADQL subset query (exit 1 when truncated)",
            _query,
            (cc.arg("adql"), _AS_OF_ARG, _MAX_ROWS_ARG, _FORMAT_ARG, _OUTPUT_ARG),
            raw_result=True,
        ),
        cc.mutate(
            "save-query",
            "save a validated ADQL query under a code",
            create_saved_query,
            (
                cc.CODE,
                cc.NAME,
                cc.req("--adql"),
                cc.arg("--visibility", choices=VO_VISIBILITIES, default="private"),
                cc.NOTES,
            ),
        ),
        cc.read_command(
            "list-queries",
            "list saved queries visible to the actor",
            list_saved_queries,
            (
                *cc.LIMIT_OFFSET_ARGS,
                cc.choice("--visibility", VO_VISIBILITIES),
                cc.opt("--owner", "owner_actor"),
            ),
            kind="rows",
            derived={"actor": _actor_of},
        ),
        cc.row_command(
            "show-query",
            "show one saved query visible to the actor",
            get_saved_query,
            (cc.CODE,),
            derived={"actor": _actor_of},
        ),
        cc.mutate(
            "update-query",
            "update a saved query you own (ADQL revalidated)",
            update_saved_query,
            (
                cc.CODE,
                cc.opt("--name"),
                cc.opt("--adql"),
                cc.choice("--visibility", VO_VISIBILITIES),
                cc.opt("--notes"),
            ),
        ),
        cc.mutate(
            "delete-query",
            "delete a saved query you own",
            delete_saved_query,
            (cc.CODE,),
        ),
        cc.mutate(
            "run-saved",
            "run a saved query, recording the run (exit 1 when truncated)",
            _run_saved,
            (cc.CODE, _AS_OF_ARG, _MAX_ROWS_ARG, _FORMAT_ARG, _OUTPUT_ARG),
            raw_result=True,
        ),
        permission="registry-write",
    )
