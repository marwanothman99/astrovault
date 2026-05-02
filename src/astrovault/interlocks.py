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

from astrovault.errors import conflict, denied, state
from astrovault.registry_shapes import read_shapes
from astrovault.registry_write import insert_row, now_text, update_row
from astrovault.safety_common import (
    AssetScope,
    RunAssets,
    require_scope_asset,
    runs_for_scope,
)
from astrovault.store import Row, Store
from astrovault.validation_text import optional_text, require_actor_code, require_choice, require_text
from astrovault.vocab_operations import ASSET_SCOPES, INTERLOCK_STATUSES, INTERLOCK_TYPES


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
    stamp = now_text()
    if existing is not None and existing["status"] == "engaged":
        raise conflict(
            "interlock_already_engaged",
            f"interlock {spec.code} is already engaged on "
            f"{existing['scope_type']} {existing['scope_code']} by {existing['engaged_by']}",
        )
    values: dict[str, object] = {
        "scope_type": spec.scope.scope_type,
        "scope_code": spec.scope.scope_code,
        "interlock_type": spec.interlock_type,
        "status": "engaged",
        "reason": spec.reason,
        "engaged_by": actor,
        "engaged_at": stamp,
        "released_by": None,
        "released_at": None,
        "release_reason": "",
        "updated_at": stamp,
    }
    if existing is not None:
        update_row(store, "safety_interlocks", spec.code, values)
    else:
        insert_row(store, "safety_interlocks", {"code": spec.code, **values})
    store.audit(
        actor,
        "interlock.engage",
        "safety_interlock",
        spec.code,
        scope=spec.scope.key,
        type=spec.interlock_type,
    )
    return store.fetch("safety_interlocks", spec.code, "safety_interlock")


def engage_interlock(
    store: Store, *, actor: str, code: str, scope: AssetScope, interlock_type: str, reason: str
) -> Row:
    actor, code = require_actor_code(actor, code)
    spec = InterlockSpec(
        code=code,
        scope=scope,
        interlock_type=require_choice(interlock_type, INTERLOCK_TYPES, "interlock_type"),
        reason=require_text(reason, "reason"),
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
    actor, code = require_actor_code(actor, code)
    release_reason = optional_text(reason, "reason")
    with store.transaction():
        interlock = store.fetch("safety_interlocks", code, "safety_interlock")
        if interlock["status"] != "engaged":
            raise state("interlock_not_engaged", f"interlock {code} is not engaged")
        if actor == interlock["engaged_by"]:
            raise denied(
                "interlock_release_segregation",
                f"{actor} engaged interlock {code}; a different actor must release it",
            )
        stamp = now_text()
        update_row(
            store,
            "safety_interlocks",
            code,
            status="released",
            released_by=actor,
            released_at=stamp,
            release_reason=release_reason,
            updated_at=stamp,
        )
        store.audit(
            actor,
            "interlock.release",
            "safety_interlock",
            code,
            engaged_by=interlock["engaged_by"],
        )
        return store.fetch("safety_interlocks", code, "safety_interlock")


get_interlock, list_interlocks = read_shapes(
    "safety_interlocks",
    "safety_interlock",
    INTERLOCK_STATUSES,
    ("code", "reason", "scope_code"),
    filters=(
        ("interlock_type", INTERLOCK_TYPES),
        ("scope_type", ASSET_SCOPES),
        ("scope_code", None),
    ),
)


def engaged_interlocks_for_run(store: Store, assets: RunAssets) -> list[Row]:
    """Engaged interlocks covering a run's site, telescope, or instrument."""
    return store.query(
        "SELECT code, scope_type, scope_code, interlock_type, reason, engaged_by "
        "FROM safety_interlocks WHERE status = 'engaged' AND "
        "((scope_type = 'site' AND scope_code = :scope_site) "
        "OR (scope_type = 'telescope' AND scope_code = :scope_telescope) "
        "OR (:scope_instrument IS NOT NULL AND scope_type = 'instrument' "
        "AND scope_code = :scope_instrument)) "
        "ORDER BY engaged_at, code",
        assets.scope_params(),
    )


def raise_if_engaged(engaged: list[Row]) -> None:
    """Refuse with the first engaged interlock named, shared by gates.

    Run starts and enclosure opening refuse identically, so the code
    and wording exist once.
    """
    if engaged:
        first = engaged[0]
        raise conflict(
            "safety_interlock_engaged",
            f"safety interlock {first['code']} ({first['interlock_type']}, "
            f"{first['scope_type']} {first['scope_code']}) is engaged: "
            f"{first['reason']}" + (f" (+{len(engaged) - 1} more)" if len(engaged) > 1 else ""),
        )


def ensure_no_engaged_interlock(store: Store, assets: RunAssets) -> None:
    """Refuse a run start while any covering interlock is engaged."""
    raise_if_engaged(engaged_interlocks_for_run(store, assets))
