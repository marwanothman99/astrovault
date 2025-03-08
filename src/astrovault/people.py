"""Institutions and the investigators who propose for observing time."""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault.declarations_registry import (
    INSTITUTION_STATUSES,
    INSTITUTION_TRANSITIONS,
    INVESTIGATOR_ROLES,
    INVESTIGATOR_STATUSES,
    INVESTIGATOR_TRANSITIONS,
)
from astrovault.errors import conflict
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.store import Row, Store
from astrovault.validation_text import (
    optional_text,
    require_actor_code,
    require_choice,
    require_code,
    require_email,
    require_text,
)

_insert_institution = inserter("institutions", "institution")
_insert_investigator = inserter("investigators", "investigator", unique_email=True)


def create_institution(
    store: Store, *, actor: str, code: str, name: str, country: str = "", contact_email: str = ""
) -> Row:
    actor, code = require_actor_code(actor, code)
    email = require_email(contact_email, "contact_email") if contact_email else ""
    values = rc.coded_values(
        code,
        name=require_text(name, "name"),
        country=optional_text(country, "country", max_length=100),
        contact_email=email,
    )
    return _insert_institution(store, values, actor, name=values["name"])


get_institution, list_institutions, set_institution_status = entity_shapes(
    "institutions",
    "institution",
    INSTITUTION_STATUSES,
    INSTITUTION_TRANSITIONS,
    ("code", "name", "country"),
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
    actor, code = require_actor_code(actor, code)
    institution_code = require_code(institution_code, "institution_code")
    values = rc.coded_values(
        code,
        institution_code=institution_code,
        full_name=require_text(full_name, "full_name", max_length=200),
        email=require_email(email),
        role=require_choice(role, INVESTIGATOR_ROLES, "role"),
    )
    with store.transaction():
        institution = store.fetch("institutions", institution_code, "institution")
        if institution["status"] != "active":
            raise conflict(
                "institution_not_active",
                f"institution {institution_code} is {institution['status']}; "
                "investigators can only join active institutions",
            )
        return _insert_investigator(
            store,
            values,
            actor,
            institution=institution_code,
            role=values["role"],
        )


get_investigator, list_investigators, set_investigator_status = entity_shapes(
    "investigators",
    "investigator",
    INVESTIGATOR_STATUSES,
    INVESTIGATOR_TRANSITIONS,
    ("code", "full_name", "email"),
    equality_column="institution_code",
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
