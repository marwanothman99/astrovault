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
from astrovault.store import Row, Store


def create_institution(
    store: Store, *, actor: str, code: str, name: str, country: str = "", contact_email: str = ""
) -> Row:
    actor = v.require_actor(actor)
    code = v.require_code(code)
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
        rc.insert_row(store, "institutions", values)
        store.audit(actor, "institution.create", "institution", code, {"name": values["name"]})
        return store.fetch("institutions", code, "institution")


def get_institution(store: Store, code: str) -> Row:
    return store.fetch("institutions", v.require_code(code), "institution")


def list_institutions(store: Store, page: rc.Page | None = None) -> tuple[list[Row], int]:
    return rc.list_entities(
        store,
        "institutions",
        statuses=INSTITUTION_STATUSES,
        search_columns=("code", "name", "country"),
        page=page,
    )


def set_institution_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    return rc.set_status(
        store,
        actor=actor,
        table="institutions",
        label="institution",
        code=code,
        status=status,
        statuses=INSTITUTION_STATUSES,
        transitions=INSTITUTION_TRANSITIONS,
        audit_action="institution.status",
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
    actor = v.require_actor(actor)
    code = v.require_code(code)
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


def get_investigator(store: Store, code: str) -> Row:
    return store.fetch("investigators", v.require_code(code), "investigator")


def list_investigators(
    store: Store, *, institution_code: str | None = None, page: rc.Page | None = None
) -> tuple[list[Row], int]:
    return rc.list_entities(
        store,
        "investigators",
        statuses=INVESTIGATOR_STATUSES,
        search_columns=("code", "full_name", "email"),
        page=page,
        equality=("institution_code", institution_code),
    )


def set_investigator_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    return rc.set_status(
        store,
        actor=actor,
        table="investigators",
        label="investigator",
        code=code,
        status=status,
        statuses=INVESTIGATOR_STATUSES,
        transitions=INVESTIGATOR_TRANSITIONS,
        audit_action="investigator.status",
    )
