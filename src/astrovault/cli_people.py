"""CLI surface for institutions, investigators, and the audit trail."""

from __future__ import annotations

from typing import Any

from astrovault import cli_common as cc
from astrovault import people
from astrovault.audit import list_audit
from astrovault.declarations import (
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
        ),
        cc.show_command("institution", people.get_institution),
        cc.list_command("institutions", people.list_institutions),
        cc.status_command("institution", INSTITUTION_STATUSES, people.set_institution_status),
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
        ),
        cc.show_command("investigator", people.get_investigator),
        cc.list_command(
            "investigators",
            people.list_investigators,
            extra_args=(cc.arg("--institution", default=None, dest="institution_code"),),
            fields={"institution_code": "institution_code"},
        ),
        cc.status_command("investigator", INVESTIGATOR_STATUSES, people.set_investigator_status),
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
            ),
            fields={"actor": "actor_filter", "entity": "entity", "entity_id": "entity_id"},
        ),
    )
