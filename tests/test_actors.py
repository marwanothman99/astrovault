"""Actors, roles, and the strict-mode authorisation matrix."""

from __future__ import annotations

import pytest

from astrovault import actors
from astrovault.declarations import PERMISSION_GROUPS, ROLE_PERMISSIONS
from astrovault.errors import ConflictError, NotFoundError, PermissionDeniedError, ValidationError
from astrovault.registry_common import Page
from astrovault.store import Store
from tests.conftest import raises_code

ROLES = ("admin", "operator", "observer", "billing", "safety-officer")


def seed_roles(store: Store) -> None:
    for role in ROLES:
        actors.create_actor(store, actor="root", code=f"{role}-1", name=role.title(), role=role)


def test_create_get_list_and_bootstrap_audit(store: Store) -> None:
    row = actors.create_actor(store, actor="anyone", code="root", name="Root", role="admin")
    assert row["status"] == "active" and row["role"] == "admin"
    assert actors.get_actor(store, "root")["name"] == "Root"
    actors.create_actor(store, actor="root", code="op-1", name="Op")
    rows, total = actors.list_actors(store, role="operator", page=Page(search="Op"))
    assert total == 1 and rows[0]["code"] == "op-1"
    rows, total = actors.list_actors(store)
    assert total == 2
    audit = store.query("SELECT detail FROM audit_log WHERE action = 'actor.create' ORDER BY id")
    assert '"bootstrap": true' in audit[0]["detail"]
    assert '"bootstrap": false' in audit[1]["detail"]
    assert not actors.actors_empty(store)


def test_create_refuses_duplicates_and_bad_values(store: Store) -> None:
    actors.create_actor(store, actor="root", code="root", name="Root", role="admin")
    with raises_code(ConflictError, "actor_exists", 1):
        actors.create_actor(store, actor="root", code="root", name="Other")
    with raises_code(ConflictError, "actor_name_exists", 1):
        actors.create_actor(store, actor="root", code="root-2", name="Root")
    with raises_code(ValidationError, "invalid_choice", 2):
        actors.create_actor(store, actor="root", code="x-1", name="X", role="superuser")
    with raises_code(ValidationError, "invalid_code", 2):
        actors.create_actor(store, actor="root", code="Bad Code", name="X")
    with raises_code(NotFoundError, "actor_not_found", 1):
        actors.get_actor(store, "ghost")
    with raises_code(ValidationError, "invalid_choice", 2):
        actors.list_actors(store, role="superuser")


def test_status_and_role_changes_are_audited(store: Store) -> None:
    actors.create_actor(store, actor="root", code="op-1", name="Op")
    assert actors.set_actor_role(store, actor="root", code="op-1", role="billing")["role"] == (
        "billing"
    )
    with raises_code(ConflictError, "actor_role_same", 1):
        actors.set_actor_role(store, actor="root", code="op-1", role="billing")
    with raises_code(ValidationError, "invalid_choice", 2):
        actors.set_actor_role(store, actor="root", code="op-1", role="root")
    assert (
        actors.set_actor_status(store, actor="root", code="op-1", status="disabled")["status"]
        == "disabled"
    )
    assert (
        actors.set_actor_status(store, actor="root", code="op-1", status="active")["status"]
        == "active"
    )
    actions = [row["action"] for row in store.query("SELECT action FROM audit_log ORDER BY id")]
    assert actions == ["actor.create", "actor.role", "actor.status", "actor.status"]


@pytest.mark.parametrize("role", ROLES)
def test_authorize_matrix(store: Store, role: str) -> None:
    seed_roles(store)
    for group in PERMISSION_GROUPS:
        if group in ROLE_PERMISSIONS[role]:
            assert actors.authorize(store, f"{role}-1", group)["role"] == role
        else:
            with raises_code(PermissionDeniedError, "permission_denied", 1):
                actors.authorize(store, f"{role}-1", group)


def test_authorize_refuses_unknown_disabled_and_bad_group(store: Store) -> None:
    seed_roles(store)
    with raises_code(PermissionDeniedError, "actor_not_registered", 1):
        actors.authorize(store, "ghost", "read")
    actors.set_actor_status(store, actor="root", code="admin-1", status="disabled")
    with raises_code(PermissionDeniedError, "actor_disabled", 1):
        actors.authorize(store, "admin-1", "read")
    with raises_code(PermissionDeniedError, "unknown_permission_group", 1):
        actors.authorize(store, "operator-1", "everything")
