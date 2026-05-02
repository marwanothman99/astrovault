"""CLI surface for institutions, investigators, actors, and the audit trail."""

from __future__ import annotations

from typing import Any

from astrovault import actors, people
from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault.audit import list_audit
from astrovault.vocab_operations import ACTOR_ROLES, ACTOR_STATUSES
from astrovault.vocab_registry import INSTITUTION_STATUSES, INVESTIGATOR_ROLES, INVESTIGATOR_STATUSES


def register_people(subparsers: Any) -> None:
    cg.registry_group(
        subparsers,
        "institution",
        "institutions",
        cmd.mutate(
            "create",
            "register an institution",
            people.create_institution,
            (
                ca.CODE,
                ca.NAME,
                ca.text_arg("--country"),
                ca.arg("--contact-email", default="", dest="contact_email"),
            ),
        ),
        cmd.show_command("institution", people.get_institution),
        cmd.list_command("institutions", people.list_institutions),
        cmd.status_command("institution", INSTITUTION_STATUSES, people.set_institution_status),
    )
    cg.registry_group(
        subparsers,
        "investigator",
        "investigators",
        cmd.mutate(
            "create",
            "register an investigator",
            people.create_investigator,
            (
                ca.CODE,
                ca.req("--institution", "institution_code"),
                ca.req("--name", "full_name"),
                ca.req("--email"),
                ca.arg("--role", default="co-investigator", choices=INVESTIGATOR_ROLES),
            ),
        ),
        cmd.show_command("investigator", people.get_investigator),
        cmd.list_command(
            "investigators",
            people.list_investigators,
            extra_args=(ca.opt("--institution", "institution_code"),),
        ),
        cmd.status_command("investigator", INVESTIGATOR_STATUSES, people.set_investigator_status),
    )
    cg.admin_group(
        subparsers,
        "actor",
        "registered actors and roles (strict-mode permissions)",
        cmd.mutate(
            "create",
            "register an actor (first actor bootstraps without authorisation)",
            actors.create_actor,
            (ca.CODE, ca.NAME, ca.arg("--role", default="operator", choices=ACTOR_ROLES)),
        ),
        cmd.show_command("actor", actors.get_actor),
        cmd.list_command(
            "actors", actors.list_actors, extra_args=(ca.choice("--role", ACTOR_ROLES),)
        ),
        cmd.status_command("actor", ACTOR_STATUSES, actors.set_actor_status),
        cmd.mutate(
            "role",
            "change an actor role",
            actors.set_actor_role,
            (ca.CODE, ca.arg("role", choices=ACTOR_ROLES)),
        ),
    )
    cg.add_group(
        subparsers,
        "audit",
        "audit trail",
        cmd.paged_command(
            "list",
            "list audit entries, newest first",
            list_audit,
            (
                ca.opt("--actor-filter", "actor_filter"),
                ca.opt("--entity"),
                ca.opt("--entity-id", "entity_id"),
                ca.arg("--since", default=None, help="only entries at/after this ISO datetime"),
                ca.arg("--until", default=None, help="only entries at/before this ISO datetime"),
            ),
            fields={"actor": "actor_filter"},
        ),
    )
