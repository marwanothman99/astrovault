"""Saved ADQL queries: named, validated, owner-scoped sharing.

A saved query is validated against the VO catalogue at save time
(parse plus compile), so a stored statement can only fail later on
environment, never on syntax or an unknown column. The owner actor
is recorded; ``public`` queries are visible to every actor and
``private`` ones only to their owner — enforced here in the domain
for show, list, and run, in strict and non-strict mode alike (the
CLI passes the invocation actor when one is given; an anonymous
reader sees public queries only). Only the owner may update or
delete a saved query.

Running a saved query is a mutation: it increments ``run_count``,
stamps ``last_run_at``, and audits, so the CLI requires an actor
for ``vo run-saved`` even though ad-hoc ``vo query`` is a read.
The count moves only after a successful execution; a truncated
(partial) result still counts as a run.
"""

from __future__ import annotations

from astrovault import validation_text as vt
from astrovault.errors import denied
from astrovault.registry_tables import MAX_PAGE_SIZE
from astrovault.registry_write import (
    add_notes_change,
    apply_update,
    ensure_absent,
    insert_row,
    now_text,
    require_changes,
    update_row,
)
from astrovault.store import Row, Store
from astrovault.validation_numbers import require_int
from astrovault.vo_query import execute_query, validate_adql
from astrovault.vocab_vo import VO_DEFAULT_MAX_ROWS, VO_VISIBILITIES

_LABEL = "saved_query"


def _visible(row: Row, actor: str | None) -> bool:
    return row["visibility"] == "public" or (actor is not None and row["owner_actor"] == actor)


def _fetch_visible(store: Store, code: str, actor: str | None) -> Row:
    row = store.fetch("saved_queries", vt.require_code(code), _LABEL)
    if not _visible(row, actor):
        raise denied(
            "saved_query_private",
            f"saved query {code} is private to its owner {row['owner_actor']}",
        )
    return row


def _fetch_owned(store: Store, code: str, actor: str) -> Row:
    row = store.fetch("saved_queries", code, _LABEL)
    if row["owner_actor"] != actor:
        raise denied(
            "saved_query_not_owner",
            f"saved query {code} belongs to {row['owner_actor']}; only the owner may change it",
        )
    return row


def create_saved_query(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    adql: str,
    visibility: str = "private",
    notes: str = "",
) -> Row:
    actor, code = vt.require_actor_code(actor, code)
    checked = validate_adql(adql.strip() if isinstance(adql, str) else adql)
    values = {
        "code": code,
        "name": vt.require_text(name, "name", max_length=200),
        "adql": adql.strip(),
        "owner_actor": actor,
        "visibility": vt.require_choice(visibility, VO_VISIBILITIES, "visibility"),
        "run_count": 0,
        "last_run_at": None,
        "notes": vt.optional_text(notes, "notes"),
    }
    with store.transaction():
        ensure_absent(store, "saved_queries", code, _LABEL)
        insert_row(store, "saved_queries", values)
        store.audit_action(
            actor,
            "saved_query.create",
            code,
            visibility=values["visibility"],
            table=checked["table"],
        )
        return store.fetch("saved_queries", code, _LABEL)


def get_saved_query(store: Store, code: str, *, actor: str | None = None) -> Row:
    """One saved query, if public or owned by ``actor``."""
    return _fetch_visible(store, code, vt.require_actor(actor) if actor else None)


def list_saved_queries(
    store: Store,
    *,
    actor: str | None = None,
    visibility: str | None = None,
    owner_actor: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    """Saved queries visible to ``actor`` (public plus their own), paged."""
    viewer = vt.require_actor(actor) if actor else ""
    wanted_visibility = vt.optional_choice(visibility, VO_VISIBILITIES, "visibility")
    wanted_owner = vt.require_actor(owner_actor) if owner_actor else None
    page_limit = require_int(limit, "limit", minimum=1, maximum=MAX_PAGE_SIZE)
    page_offset = require_int(offset, "offset", minimum=0, maximum=10**9)
    where = (
        "(visibility = 'public' OR owner_actor = ?) "
        "AND (? IS NULL OR visibility = ?) AND (? IS NULL OR owner_actor = ?)"
    )
    params = (viewer, wanted_visibility, wanted_visibility, wanted_owner, wanted_owner)
    count_sql = "".join(("SELECT COUNT(*) AS n FROM saved_queries WHERE ", where))
    list_sql = "".join(
        ("SELECT * FROM saved_queries WHERE ", where, " ORDER BY code LIMIT ? OFFSET ?")
    )
    total_row = store.query_one(count_sql, params)
    rows = store.query(list_sql, (*params, page_limit, page_offset))
    assert total_row is not None  # noqa: S101 - COUNT always returns a row
    return rows, int(total_row["n"])


def update_saved_query(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str | None = None,
    adql: str | None = None,
    visibility: str | None = None,
    notes: str | None = None,
) -> Row:
    """Owner-only update; a replacement ADQL is revalidated before saving."""
    actor, code = vt.require_actor_code(actor, code)
    changes: dict[str, object] = {}
    if name is not None:
        changes["name"] = vt.require_text(name, "name", max_length=200)
    if adql is not None:
        validate_adql(adql.strip() if isinstance(adql, str) else adql)
        changes["adql"] = adql.strip()
    if visibility is not None:
        changes["visibility"] = vt.require_choice(visibility, VO_VISIBILITIES, "visibility")
    add_notes_change(changes, notes)
    require_changes(changes)
    with store.transaction():
        _fetch_owned(store, code, actor)
        return apply_update(
            store,
            actor,
            code,
            changes,
            "saved_query.update",
            {"fields": sorted(changes)},
            table="saved_queries",
            label=_LABEL,
        )


def delete_saved_query(store: Store, *, actor: str, code: str) -> Row:
    """Owner-only delete, audited; returns the removed row marked deleted."""
    actor, code = vt.require_actor_code(actor, code)
    with store.transaction():
        row = _fetch_owned(store, code, actor)
        store.conn.execute("DELETE FROM saved_queries WHERE code = ?", (code,))
        store.audit_action(actor, "saved_query.delete", code, name=row["name"])
        return {**row, "deleted": True}


def run_saved_query(
    store: Store,
    *,
    actor: str,
    code: str,
    as_of: str | None = None,
    max_rows: int = VO_DEFAULT_MAX_ROWS,
) -> dict[str, object]:
    """Execute a saved query and record the run (count, stamp, audit)."""
    actor, code = vt.require_actor_code(actor, code)
    row = _fetch_visible(store, code, actor)
    result = execute_query(store, str(row["adql"]), as_of=as_of, max_rows=max_rows)
    stamp = now_text()
    with store.transaction():
        current = _fetch_visible(store, code, actor)
        run_count = int(current["run_count"]) + 1
        update_row(store, "saved_queries", code, run_count=run_count, last_run_at=stamp)
        store.audit_action(
            actor,
            "saved_query.run",
            code,
            table=result["table"],
            row_count=result["row_count"],
            truncated=result["truncated"],
        )
    return {
        **result,
        "saved_query": code,
        "saved_query_name": row["name"],
        "run_count": run_count,
        "last_run_at": stamp,
    }
