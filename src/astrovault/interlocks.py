"""Safety interlocks: engaged stops that refuse run starts.

An interlock scopes to a site, telescope, or instrument. Engaging one is
always allowed — safety first — even while a run is in progress on the
asset; that run is flagged in the response and an incident is suggested,
never auto-created. Creating a run while an interlock is engaged is
allowed (the schedule may be planned ahead), but starting it is refused
until every covering interlock is released. Release is segregated: the
actor who engaged an interlock cannot release it, for every type
including manual-hold, so no single operator both stops and restarts an
asset unobserved.
"""

from __future__ import annotations

from dataclasses import dataclass

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import INTERLOCK_STATUSES, INTERLOCK_TYPES
from astrovault.errors import ConflictError, PermissionDeniedError, StateError
from astrovault.safety_common import (
    AssetScope,
    RunAssets,
    optional_scope_filters,
    require_scope_asset,
    runs_for_scope,
    scope_match_sql,
)
from astrovault.store import Row, Store


@dataclass(frozen=True)
class InterlockSpec:
    """One validated interlock engagement, ready to write in a transaction."""

    code: str
    scope: AssetScope
    interlock_type: str
    reason: str


def insert_interlock(store: Store, *, actor: str, spec: InterlockSpec) -> Row:
    """Engage (or re-engage a released) interlock in the caller's transaction.

    Shared by direct engagement and incident escalation.
    """
    require_scope_asset(store, spec.scope)
    existing = store.query_one("SELECT * FROM safety_interlocks WHERE code = ?", (spec.code,))
    stamp = rc.now_text()
    if existing is not None and existing["status"] == "engaged":
        raise ConflictError(
            f"interlock {spec.code} is already engaged on "
            f"{existing['scope_type']} {existing['scope_code']} by {existing['engaged_by']}",
            code="interlock_already_engaged",
        )
    if existing is not None:
        store.conn.execute(
            "UPDATE safety_interlocks SET scope_type = ?, scope_code = ?, "
            "interlock_type = ?, status = 'engaged', reason = ?, engaged_by = ?, "
            "engaged_at = ?, released_by = NULL, released_at = NULL, "
            "release_reason = '', updated_at = ? WHERE code = ?",
            (
                spec.scope.scope_type,
                spec.scope.scope_code,
                spec.interlock_type,
                spec.reason,
                actor,
                stamp,
                stamp,
                spec.code,
            ),
        )
    else:
        rc.insert_row(
            store,
            "safety_interlocks",
            {
                "code": spec.code,
                "scope_type": spec.scope.scope_type,
                "scope_code": spec.scope.scope_code,
                "interlock_type": spec.interlock_type,
                "status": "engaged",
                "reason": spec.reason,
                "engaged_by": actor,
                "engaged_at": stamp,
            },
        )
    store.audit(
        actor,
        "interlock.engage",
        "safety_interlock",
        spec.code,
        {"scope": spec.scope.key, "type": spec.interlock_type},
    )
    return store.fetch("safety_interlocks", spec.code, "safety_interlock")


def engage_interlock(
    store: Store,
    *,
    actor: str,
    code: str,
    scope: AssetScope,
    interlock_type: str,
    reason: str,
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    spec = InterlockSpec(
        code=code,
        scope=scope,
        interlock_type=v.require_choice(interlock_type, INTERLOCK_TYPES, "interlock_type"),
        reason=v.require_text(reason, "reason"),
    )
    with store.transaction():
        interlock = insert_interlock(store, actor=actor, spec=spec)
        running = runs_for_scope(store, scope, statuses=("in_progress",))
        interlock["in_progress_runs"] = running
        interlock["in_progress_run_codes"] = [run["code"] for run in running]
        interlock["incident_suggested"] = bool(running)
        return interlock


def release_interlock(store: Store, *, actor: str, code: str, reason: str = "") -> Row:
    """Release an engaged interlock; the engager may not release their own."""
    actor, code = v.require_actor_code(actor, code)
    release_reason = v.optional_text(reason, "reason")
    with store.transaction():
        interlock = store.fetch("safety_interlocks", code, "safety_interlock")
        if interlock["status"] != "engaged":
            raise StateError(f"interlock {code} is not engaged", code="interlock_not_engaged")
        if actor == interlock["engaged_by"]:
            raise PermissionDeniedError(
                f"{actor} engaged interlock {code}; a different actor must release it",
                code="interlock_release_segregation",
            )
        store.conn.execute(
            "UPDATE safety_interlocks SET status = 'released', released_by = ?, "
            "released_at = ?, release_reason = ?, updated_at = ? WHERE code = ?",
            (actor, rc.now_text(), release_reason, rc.now_text(), code),
        )
        store.audit(
            actor,
            "interlock.release",
            "safety_interlock",
            code,
            {"engaged_by": interlock["engaged_by"]},
        )
        return store.fetch("safety_interlocks", code, "safety_interlock")


def get_interlock(store: Store, code: str) -> Row:
    return store.fetch("safety_interlocks", v.require_code(code), "safety_interlock")


def list_interlocks(
    store: Store,
    *,
    interlock_type: str | None = None,
    scope_type: str | None = None,
    scope_code: str | None = None,
    page: rc.Page | None = None,
) -> tuple[list[Row], int]:
    scope_type, scope_code = optional_scope_filters(scope_type, scope_code)
    return rc.list_entities(
        store,
        "safety_interlocks",
        statuses=INTERLOCK_STATUSES,
        search_columns=("code", "reason", "scope_code"),
        page=page,
        filters=(
            (
                "interlock_type",
                v.optional_choice(interlock_type, INTERLOCK_TYPES, "interlock_type"),
            ),
            ("scope_type", scope_type),
            ("scope_code", scope_code),
        ),
    )


def engaged_interlocks_for_run(store: Store, assets: RunAssets) -> list[Row]:
    """Engaged interlocks covering a run's site, telescope, or instrument."""
    return store.query(
        "SELECT code, scope_type, scope_code, interlock_type, reason, engaged_by "  # noqa: S608
        f"FROM safety_interlocks WHERE status = 'engaged' AND {scope_match_sql()} "
        "ORDER BY engaged_at, code",
        assets.scope_params(),
    )


def ensure_no_engaged_interlock(store: Store, assets: RunAssets) -> None:
    """Refuse a run start while any covering interlock is engaged."""
    engaged = engaged_interlocks_for_run(store, assets)
    if engaged:
        first = engaged[0]
        raise ConflictError(
            f"safety interlock {first['code']} ({first['interlock_type']}, "
            f"{first['scope_type']} {first['scope_code']}) is engaged: "
            f"{first['reason']}" + (f" (+{len(engaged) - 1} more)" if len(engaged) > 1 else ""),
            code="safety_interlock_engaged",
        )
