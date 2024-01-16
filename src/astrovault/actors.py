"""Actors, roles, and strict-mode authorisation.

An actor is a registered identity with one role from the declared
vocabulary. Registration is always available (it is how the registry is
populated); *enforcement* is opt-in. In the default attribution-only mode
any non-blank actor string may mutate and is recorded in the audit trail,
exactly as before actors existed. In strict mode (``--strict-actors`` or
``ASTROVAULT_STRICT_ACTORS=1``) the CLI calls :func:`authorize` before every
mutation: the actor must exist, be active, and hold the command's
permission group under the declared role matrix.

Bootstrap: while the actors table is empty, the first actor may be created
by any claimed actor string in either mode — there is nobody to authorise
against yet. From the second actor on, strict mode requires an active
admin for actor management. Create the first actor as an admin, or strict
mode will lock actor management until the database is edited by hand.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import (
    ACTOR_ROLES,
    ACTOR_STATUSES,
    ACTOR_TRANSITIONS,
    PERMISSION_GROUPS,
    ROLE_PERMISSIONS,
)
from astrovault.errors import ConflictError, PermissionDeniedError
from astrovault.store import Row, Store


def create_actor(store: Store, *, actor: str, code: str, name: str, role: str = "operator") -> Row:
    actor, code = v.require_actor_code(actor, code)
    values: dict[str, object] = {
        "code": code,
        "name": v.require_text(name, "name", max_length=200),
        "role": v.require_choice(role, ACTOR_ROLES, "role"),
        "status": "active",
    }
    with store.transaction():
        rc.ensure_absent(store, "actors", code, "actor")
        clash = store.query_one("SELECT code FROM actors WHERE name = ?", (values["name"],))
        if clash is not None:
            raise ConflictError(
                f"actor name already registered to {clash['code']}: {values['name']}",
                code="actor_name_exists",
            )
        bootstrap = actors_empty(store)
        rc.insert_row(store, "actors", values)
        store.audit(
            actor,
            "actor.create",
            "actor",
            code,
            {"name": values["name"], "role": values["role"], "bootstrap": bootstrap},
        )
        return store.fetch("actors", code, "actor")


def get_actor(store: Store, code: str) -> Row:
    return store.fetch("actors", v.require_code(code), "actor")


def list_actors(
    store: Store, *, role: str | None = None, page: rc.Page | None = None
) -> tuple[list[Row], int]:
    return rc.list_entities(
        store,
        "actors",
        statuses=ACTOR_STATUSES,
        search_columns=("code", "name"),
        page=page,
        filters=(("role", v.optional_choice(role, ACTOR_ROLES, "role")),),
    )


def set_actor_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    return rc.set_status(
        store,
        actor=actor,
        table="actors",
        label="actor",
        code=code,
        status=status,
        statuses=ACTOR_STATUSES,
        transitions=ACTOR_TRANSITIONS,
        audit_action="actor.status",
    )


def set_actor_role(store: Store, *, actor: str, code: str, role: str) -> Row:
    actor, code = v.require_actor_code(actor, code)
    role = v.require_choice(role, ACTOR_ROLES, "role")
    with store.transaction():
        current = store.fetch("actors", code, "actor")
        if current["role"] == role:
            raise ConflictError(f"actor {code} already has role {role}", code="actor_role_same")
        rc.update_row(store, "actors", code, {"role": role})
        store.audit(actor, "actor.role", "actor", code, {"from": current["role"], "to": role})
        return store.fetch("actors", code, "actor")


def actors_empty(store: Store) -> bool:
    row = store.query_one("SELECT COUNT(*) AS n FROM actors")
    return row is None or int(row["n"]) == 0


def authorize(store: Store, actor: str, permission: str) -> Row:
    """Strict-mode gate: existing, active actor holding ``permission``.

    Every failure is a :class:`PermissionDeniedError` (exit 1) with a
    distinct stable code, so scripts can tell an unregistered actor from a
    disabled one from a role that simply lacks the group.
    """
    if permission not in PERMISSION_GROUPS:
        raise PermissionDeniedError(
            f"unknown permission group: {permission}", code="unknown_permission_group"
        )
    row = store.query_one("SELECT * FROM actors WHERE code = ?", (actor,))
    if row is None:
        raise PermissionDeniedError(
            f"actor is not registered (strict mode): {actor}", code="actor_not_registered"
        )
    if row["status"] != "active":
        raise PermissionDeniedError(f"actor is disabled: {actor}", code="actor_disabled")
    if permission not in ROLE_PERMISSIONS[str(row["role"])]:
        raise PermissionDeniedError(
            f"actor {actor} with role {row['role']} may not perform {permission}",
            code="permission_denied",
        )
    return row
