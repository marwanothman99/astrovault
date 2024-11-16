"""Institutions and the investigators who propose for observing time."""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import (
    INSTITUTION_STATUSES,
    INSTITUTION_TRANSITIONS,
    INVESTIGATOR_ROLES,
    INVESTIGATOR_STATUSES,
    INVESTIGATOR_TRANSITIONS,
)
from astrovault.errors import conflict
from astrovault.registry_shapes import getter, insert_audited, lister, status_setter
from astrovault.store import Row, Store


def create_institution(
    store: Store, *, actor: str, code: str, name: str, country: str = "", contact_email: str = ""
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    email = v.require_email(contact_email, "contact_email") if contact_email else ""
    values = rc.coded_values(
        code,
        "active",
        name=v.require_text(name, "name"),
        country=v.optional_text(country, "country", max_length=100),
        contact_email=email,
    )
    with store.transaction():
        rc.ensure_absent(store, "institutions", code, "institution")
        return insert_audited(
            store,
            "institutions",
            "institution",
            values,
            actor,
            name=values["name"],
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
    values = rc.coded_values(
        code,
        "active",
        institution_code=institution_code,
        full_name=v.require_text(full_name, "full_name", max_length=200),
        email=v.require_email(email),
        role=v.require_choice(role, INVESTIGATOR_ROLES, "role"),
    )
    with store.transaction():
        rc.ensure_absent(store, "investigators", code, "investigator")
        institution = store.fetch("institutions", institution_code, "institution")
        if institution["status"] != "active":
            raise conflict(
                "institution_not_active",
                f"institution {institution_code} is {institution['status']}; "
                "investigators can only join active institutions",
            )
        return insert_audited(
            store,
            "investigators",
            "investigator",
            values,
            actor,
            institution=institution_code,
            role=values["role"],
            unique_email=True,
        )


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


def require_active_investigator(store: Store, code: str, label: str) -> Row:
    """An active investigator, or a conflict naming the label's state."""
    person = store.fetch("investigators", code, "investigator")
    if person["status"] != "active":
        raise conflict(f"{label}_not_active", f"{label} {code} is {person['status']}")
    return person


def require_active_pi(store: Store, pi_code: str, noun: str) -> Row:
    """An active principal investigator able to lead ``noun``."""
    pi = store.fetch("investigators", pi_code, "investigator")
    if pi["role"] != "principal-investigator":
        raise conflict(
            "pi_role_required",
            f"investigator {pi_code} has role {pi['role']}; "
            f"only a principal-investigator may lead {noun}",
        )
    if pi["status"] != "active":
        raise conflict("pi_not_active", f"principal investigator {pi_code} is {pi['status']}")
    return pi
