"""CLI surface for institutions, investigators, and the audit trail."""

from __future__ import annotations

from typing import Any

from astrovault import people
from astrovault.audit import list_audit
from astrovault.cli_common import (
    Command,
    add_group,
    arg,
    list_command,
    paged_command,
    show_command,
    status_command,
)
from astrovault.declarations import (
    INSTITUTION_STATUSES,
    INVESTIGATOR_ROLES,
    INVESTIGATOR_STATUSES,
)


def register_people(subparsers: Any) -> None:
    add_group(
        subparsers,
        "institution",
        "institutions",
        Command(
            "create",
            "register an institution",
            people.create_institution,
            args=(
                arg("code"),
                arg("--name", required=True),
                arg("--country", default=""),
                arg("--contact-email", default="", dest="contact_email"),
            ),
        ),
        show_command("institution", people.get_institution),
        list_command("institutions", people.list_institutions),
        status_command("institution", INSTITUTION_STATUSES, people.set_institution_status),
    )
    add_group(
        subparsers,
        "investigator",
        "investigators",
        Command(
            "create",
            "register an investigator",
            people.create_investigator,
            args=(
                arg("code"),
                arg("--institution", required=True, dest="institution_code"),
                arg("--name", required=True, dest="full_name"),
                arg("--email", required=True),
                arg("--role", default="co-investigator", choices=INVESTIGATOR_ROLES),
            ),
        ),
        show_command("investigator", people.get_investigator),
        list_command(
            "investigators",
            people.list_investigators,
            extra_args=(arg("--institution", default=None, dest="institution_code"),),
            fields={"institution_code": "institution_code"},
        ),
        status_command("investigator", INVESTIGATOR_STATUSES, people.set_investigator_status),
    )
    add_group(
        subparsers,
        "audit",
        "audit trail",
        paged_command(
            "list",
            "list audit entries, newest first",
            list_audit,
            args=(
                arg("--actor-filter", default=None, dest="actor_filter"),
                arg("--entity", default=None),
                arg("--entity-id", default=None, dest="entity_id"),
            ),
            fields={"actor": "actor_filter", "entity": "entity", "entity_id": "entity_id"},
        ),
    )
