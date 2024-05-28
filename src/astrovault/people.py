"""Institutions and the investigators who propose for observing time."""

from __future__ import annotations

import sqlite3

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import (
    INSTITUTION_STATUSES,
    INSTITUTION_TRANSITIONS,
    INVESTIGATOR_ROLES,
    INVESTIGATOR_STATUSES,
    INVESTIGATOR_TRANSITIONS,
)
from astrovault.errors import ConflictError
from astrovault.registry_shapes import getter, insert_audited, lister, status_setter
from astrovault.store import Row, Store


def create_institution(
    store: Store, *, actor: str, code: str, name: str, country: str = "", contact_email: str = ""
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    email = v.require_email(contact_email, "contact_email") if contact_email else ""
    values: dict[str, object] = {
        "code": code,
        "name": v.require_text(name, "name"),
        "country": v.optional_text(country, "country", max_length=100),
        "contact_email": email,
        "status": "active",
    }
    with store.transaction():
        rc.ensure_absent(store, "institutions", code, "institution")
        return insert_audited(
            store,
            "institutions",
            "institution",
            values,
            actor=actor,
            detail={"name": values["name"]},
        )


get_institution = getter("institutions", "institution")


list_institutions = lister("institutions", INSTITUTION_STATUSES, ("code", "name", "country"))


set_institution_status = status_setter(
    "institutions", "institution", INSTITUTION_STATUSES, INSTITUTION_TRANSITIONS
)


def create_investigator(
    store: Store,
    *,
    actor: str,
    code: str,
    institution_code: str,
    full_name: str,
    email: str,
    role: str = "co-investigator",
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    institution_code = v.require_code(institution_code, "institution_code")
    values: dict[str, object] = {
        "code": code,
        "institution_code": institution_code,
        "full_name": v.require_text(full_name, "full_name", max_length=200),
        "email": v.require_email(email),
        "role": v.require_choice(role, INVESTIGATOR_ROLES, "role"),
        "status": "active",
    }
    with store.transaction():
        rc.ensure_absent(store, "investigators", code, "investigator")
        institution = store.fetch("institutions", institution_code, "institution")
        if institution["status"] != "active":
            raise ConflictError(
                f"institution {institution_code} is {institution['status']}; "
                "investigators can only join active institutions",
                code="institution_not_active",
            )
        duplicate = store.query_one(
            "SELECT code FROM investigators WHERE email = ?", (values["email"],)
        )
        if duplicate is not None:
            raise ConflictError(
                f"email {values['email']} already belongs to investigator {duplicate['code']}",
                code="email_taken",
            )
        try:
            rc.insert_row(store, "investigators", values)
        except sqlite3.IntegrityError as exc:
            # The pre-check above cannot close the race with a concurrent
            # writer; the UNIQUE constraint is the real arbiter.
            if "email" not in str(exc):
                raise
            raise ConflictError(
                f"email {values['email']} already belongs to another investigator",
                code="email_taken",
            ) from exc
        store.audit(
            actor,
            "investigator.create",
            "investigator",
            code,
            {"institution": institution_code, "role": values["role"]},
        )
        return store.fetch("investigators", code, "investigator")


get_investigator = getter("investigators", "investigator")


list_investigators = lister(
    "investigators",
    INVESTIGATOR_STATUSES,
    ("code", "full_name", "email"),
    equality_column="institution_code",
)


set_investigator_status = status_setter(
    "investigators", "investigator", INVESTIGATOR_STATUSES, INVESTIGATOR_TRANSITIONS
)
