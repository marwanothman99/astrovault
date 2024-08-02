"""CLI surface for institutions, investigators, actors, and the audit trail."""

from __future__ import annotations

from typing import Any

from astrovault import actors, people
from astrovault import cli_common as cc
from astrovault.audit import list_audit
from astrovault.declarations import (
    ACTOR_ROLES,
    ACTOR_STATUSES,
    INSTITUTION_STATUSES,
    INVESTIGATOR_ROLES,
    INVESTIGATOR_STATUSES,
)


def register_people(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "institution",
        "institutions",
        cc.Command(
            "create",
            "register an institution",
            people.create_institution,
            args=(
                cc.CODE,
                cc.NAME,
                cc.text_arg("--country"),
                cc.arg("--contact-email", default="", dest="contact_email"),
            ),
        ),
        cc.show_command("institution", people.get_institution),
        cc.list_command("institutions", people.list_institutions),
        cc.status_command("institution", INSTITUTION_STATUSES, people.set_institution_status),
        permission="registry-write",
    )
    cc.add_group(
        subparsers,
        "investigator",
        "investigators",
        cc.Command(
            "create",
            "register an investigator",
            people.create_investigator,
            args=(
                cc.CODE,
                cc.req("--institution", "institution_code"),
                cc.req("--name", "full_name"),
                cc.req("--email"),
                cc.arg("--role", default="co-investigator", choices=INVESTIGATOR_ROLES),
            ),
        ),
        cc.show_command("investigator", people.get_investigator),
        cc.list_command(
            "investigators",
            people.list_investigators,
            extra_args=(cc.opt("--institution", "institution_code"),),
        ),
        cc.status_command("investigator", INVESTIGATOR_STATUSES, people.set_investigator_status),
        permission="registry-write",
    )
    cc.add_group(
        subparsers,
        "actor",
        "registered actors and roles (strict-mode permissions)",
        cc.Command(
            "create",
            "register an actor (first actor bootstraps without authorisation)",
            actors.create_actor,
            args=(
                cc.CODE,
                cc.NAME,
                cc.arg("--role", default="operator", choices=ACTOR_ROLES),
            ),
        ),
        cc.show_command("actor", actors.get_actor),
        cc.list_command(
            "actors",
            actors.list_actors,
            extra_args=(cc.choice("--role", ACTOR_ROLES),),
        ),
        cc.status_command("actor", ACTOR_STATUSES, actors.set_actor_status),
        cc.Command(
            "role",
            "change an actor role",
            actors.set_actor_role,
            args=(cc.CODE, cc.arg("role", choices=ACTOR_ROLES)),
        ),
        permission="admin",
    )
    cc.add_group(
        subparsers,
        "audit",
        "audit trail",
        cc.paged_command(
            "list",
            "list audit entries, newest first",
            list_audit,
            args=(
                cc.opt("--actor-filter", "actor_filter"),
                cc.opt("--entity"),
                cc.opt("--entity-id", "entity_id"),
                cc.arg("--since", default=None, help="only entries at/after this ISO datetime"),
                cc.arg("--until", default=None, help="only entries at/before this ISO datetime"),
            ),
            fields={
                "actor": "actor_filter",
                "entity": "entity",
                "entity_id": "entity_id",
                "since": "since",
                "until": "until",
            },
        ),
    )
