"""Institutions and the investigators who propose for observing time."""

from __future__ import annotations

import sqlite3

from astrovault.declarations import (
    INSTITUTION_STATUSES,
    INSTITUTION_TRANSITIONS,
    INVESTIGATOR_ROLES,
    INVESTIGATOR_STATUSES,
    INVESTIGATOR_TRANSITIONS,
)
from astrovault.errors import ConflictError
from astrovault.registry_common import ensure_absent, list_rows, now_text, set_status
from astrovault.store import Row, Store
from astrovault.validation import (
    optional_text,
    require_actor,
    require_choice,
    require_code,
    require_email,
    require_text,
)


def create_institution(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    country: str = "",
    contact_email: str = "",
) -> Row:
    actor = require_actor(actor)
    code = require_code(code)
    email = require_email(contact_email, "contact_email") if contact_email else ""
    values = (
        code,
        require_text(name, "name"),
        optional_text(country, "country", max_length=100),
        email,
    )
    with store.transaction():
        ensure_absent(store, "institutions", code, "institution")
        stamp = now_text()
        store.conn.execute(
            "INSERT INTO institutions(code, name, country, contact_email, status, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, 'active', ?, ?)",
            (*values, stamp, stamp),
        )
        store.audit(actor, "institution.create", "institution", code, {"name": values[1]})
        return store.fetch("institutions", code, "institution")


def get_institution(store: Store, code: str) -> Row:
    return store.fetch("institutions", require_code(code), "institution")


def list_institutions(
    store: Store,
    *,
    status: str | None = None,
    search: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    if status is not None:
        status = require_choice(status, INSTITUTION_STATUSES, "status")
    return list_rows(
        store,
        "institutions",
        status=status,
        search=search,
        search_columns=("code", "name", "country"),
        limit=limit,
        offset=offset,
    )


def set_institution_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    return set_status(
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
    actor = require_actor(actor)
    code = require_code(code)
    institution_code = require_code(institution_code, "institution_code")
    values = (
        code,
        institution_code,
        require_text(full_name, "full_name", max_length=200),
        require_email(email),
        require_choice(role, INVESTIGATOR_ROLES, "role"),
    )
    with store.transaction():
        ensure_absent(store, "investigators", code, "investigator")
        institution = store.fetch("institutions", institution_code, "institution")
        if institution["status"] != "active":
            raise ConflictError(
                f"institution {institution_code} is {institution['status']}; "
                "investigators can only join active institutions",
                code="institution_not_active",
            )
        duplicate = store.query_one("SELECT code FROM investigators WHERE email = ?", (values[3],))
        if duplicate is not None:
            raise ConflictError(
                f"email {values[3]} already belongs to investigator {duplicate['code']}",
                code="email_taken",
            )
        stamp = now_text()
        try:
            store.conn.execute(
                "INSERT INTO investigators(code, institution_code, full_name, email, role, "
                "status, created_at, updated_at) VALUES (?, ?, ?, ?, ?, 'active', ?, ?)",
                (*values, stamp, stamp),
            )
        except sqlite3.IntegrityError as exc:
            # The pre-check above cannot close the race with a concurrent
            # writer; the UNIQUE constraint is the real arbiter.
            if "email" not in str(exc):
                raise
            raise ConflictError(
                f"email {values[3]} already belongs to another investigator",
                code="email_taken",
            ) from exc
        store.audit(
            actor,
            "investigator.create",
            "investigator",
            code,
            {"institution": institution_code, "role": values[4]},
        )
        return store.fetch("investigators", code, "investigator")


def get_investigator(store: Store, code: str) -> Row:
    return store.fetch("investigators", require_code(code), "investigator")


def list_investigators(
    store: Store,
    *,
    status: str | None = None,
    institution_code: str | None = None,
    search: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    if status is not None:
        status = require_choice(status, INVESTIGATOR_STATUSES, "status")
    return list_rows(
        store,
        "investigators",
        status=status,
        search=search,
        search_columns=("code", "full_name", "email"),
        limit=limit,
        offset=offset,
        equality=("institution_code", institution_code),
    )


def set_investigator_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    return set_status(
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
