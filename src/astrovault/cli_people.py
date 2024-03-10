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
                cc.arg("code"),
                cc.arg("--name", required=True),
                cc.arg("--country", default=""),
                cc.arg("--contact-email", default="", dest="contact_email"),
            ),
            permission="registry-write",
        ),
        cc.show_command("institution", people.get_institution),
        cc.list_command("institutions", people.list_institutions),
        cc.status_command(
            "institution", INSTITUTION_STATUSES, people.set_institution_status, "registry-write"
        ),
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
                cc.arg("code"),
                cc.arg("--institution", required=True, dest="institution_code"),
                cc.arg("--name", required=True, dest="full_name"),
                cc.arg("--email", required=True),
                cc.arg("--role", default="co-investigator", choices=INVESTIGATOR_ROLES),
            ),
            permission="registry-write",
        ),
        cc.show_command("investigator", people.get_investigator),
        cc.list_command(
            "investigators",
            people.list_investigators,
            extra_args=(cc.arg("--institution", default=None, dest="institution_code"),),
        ),
        cc.status_command(
            "investigator", INVESTIGATOR_STATUSES, people.set_investigator_status, "registry-write"
        ),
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
                cc.arg("code"),
                cc.arg("--name", required=True),
                cc.arg("--role", default="operator", choices=ACTOR_ROLES),
            ),
            permission="admin",
        ),
        cc.show_command("actor", actors.get_actor),
        cc.list_command(
            "actors",
            actors.list_actors,
            extra_args=(cc.arg("--role", default=None, choices=ACTOR_ROLES),),
        ),
        cc.status_command("actor", ACTOR_STATUSES, actors.set_actor_status, "admin"),
        cc.Command(
            "role",
            "change an actor role",
            actors.set_actor_role,
            args=(cc.arg("code"), cc.arg("role", choices=ACTOR_ROLES)),
            permission="admin",
        ),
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
                cc.arg("--actor-filter", default=None, dest="actor_filter"),
                cc.arg("--entity", default=None),
                cc.arg("--entity-id", default=None, dest="entity_id"),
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
