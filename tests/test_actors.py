"""Actors, roles, and the strict-mode authorisation matrix."""

from __future__ import annotations

import pytest

from astrovault import actors
from astrovault.declarations_operations import (
    PERMISSION_GROUPS,
    ROLE_PERMISSIONS,
)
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


def test_every_parser_command_declares_a_permission() -> None:
    """Guard: walk the whole parser; no command may lack a group."""
    import argparse

    from astrovault.cli import build_parser

    seen: list[tuple[str, str, bool]] = []

    def walk(parser: argparse.ArgumentParser, prefix: str) -> None:
        for action in parser._actions:
            if isinstance(action, argparse._SubParsersAction):
                for name, sub in action.choices.items():
                    walk(sub, f"{prefix} {name}".strip())
        defaults = parser._defaults
        if "handler" in defaults:
            seen.append((prefix, defaults.get("permission", ""), bool(defaults["mutating"])))

    walk(build_parser(), "")
    assert len(seen) > 100
    for name, permission, mutating in seen:
        assert permission in PERMISSION_GROUPS, name
        assert mutating or permission == "read", name


def test_strict_mode_cli_bootstrap_and_enforcement(tmp_path, capsys, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    from astrovault.cli import main

    db = str(tmp_path / "n.db")

    def run(actor: str, *argv: str, strict: bool = True, drain: bool = False) -> int:
        flags = ["--db", db, "--actor", actor]
        if strict:
            flags.append("--strict-actors")
        code = main([*flags, *argv])
        if drain:
            capsys.readouterr()
        return code

    site = (
        "site",
        "create",
        "cerro",
        "--name",
        "Cerro",
        "--latitude",
        "-30",
        "--longitude",
        "-70",
        "--elevation-m",
        "2200",
    )
    # Unregistered actor cannot mutate in strict mode (no actors yet).
    assert run("ghost", *site) == 1
    assert "actor_not_registered" in capsys.readouterr().err
    # Bootstrap: first actor creation needs no existing actor.
    assert (
        run("anyone", "actor", "create", "root", "--name", "Root", "--role", "admin", drain=True)
        == 0
    )
    # Second actor creation now requires admin.
    assert run("anyone", "actor", "create", "op-1", "--name", "Op") == 1
    assert run("root", "actor", "create", "op-1", "--name", "Op", "--role", "operator") == 0
    assert run("root", "actor", "create", "obs-1", "--name", "Obs", "--role", "observer") == 0
    assert run("root", "actor", "create", "bill-1", "--name", "Bill", "--role", "billing") == 0
    assert (
        run(
            "root",
            "actor",
            "create",
            "safe-1",
            "--name",
            "Safe",
            "--role",
            "safety-officer",
            drain=True,
        )
        == 0
    )
    # Operator: registry-write yes, billing/safety/admin no.
    assert run("op-1", *site) == 0
    assert run("op-1", "credits", "open", "--institution", "x-inst") == 1
    assert run("obs-1", "site", "status", "cerro", "maintenance") == 1
    assert run("bill-1", "site", "status", "cerro", "maintenance") == 1
    assert run("safe-1", "site", "status", "cerro", "maintenance", drain=True) == 1
    # Reads stay open to everyone, actor or not.
    assert main(["--db", db, "--strict-actors", "site", "list"]) == 0
    # Disabled actor is denied even with the right role.
    assert run("root", "actor", "status", "op-1", "disabled") == 0
    assert run("op-1", "site", "status", "cerro", "maintenance") == 1
    assert "actor_disabled" in capsys.readouterr().err
    # Default mode unchanged: attribution only, any actor string mutates.
    assert run("whoever", "site", "status", "cerro", "maintenance", strict=False, drain=True) == 0
    # Environment opt-in works like the flag.
    monkeypatch.setenv("ASTROVAULT_STRICT_ACTORS", "1")
    assert run("whoever", "site", "status", "cerro", "active", strict=False, drain=True) == 1


def test_actor_cli_reads_and_role(blank_db, capsys) -> None:  # type: ignore[no-untyped-def]
    from tests.conftest import run_cmd, run_json

    assert run_cmd(blank_db, "actor create root --name Root --role admin") == 0
    assert run_cmd(blank_db, "actor role root operator") == 0
    payload = run_json(blank_db, capsys, "actor show root")
    assert payload["role"] == "operator"
    payload = run_json(blank_db, capsys, "actor list --role operator")
    assert payload["total"] == 1


def test_actor_list_filters_by_status_and_search(store: Store) -> None:
    seed_roles(store)
    actors.set_actor_status(store, actor="root", code="observer-1", status="disabled")
    disabled, total = actors.list_actors(store, page=Page(status="disabled"))
    assert total == 1 and disabled[0]["code"] == "observer-1"
    found, total = actors.list_actors(store, page=Page(search="Billing"))
    assert total == 1 and found[0]["role"] == "billing"
    page, total = actors.list_actors(store, page=Page(limit=2, offset=4))
    assert total == 5 and len(page) == 1
    with raises_code(ValidationError, "invalid_choice", 2):
        actors.list_actors(store, page=Page(status="retired"))


def test_role_permission_matrix_shape() -> None:
    assert ROLE_PERMISSIONS["admin"] == PERMISSION_GROUPS
    assert ROLE_PERMISSIONS["observer"] == ("read",)
    assert "backup" not in ROLE_PERMISSIONS["operator"]
    assert "import" in ROLE_PERMISSIONS["operator"]
