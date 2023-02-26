"""CLI surface for institutions, investigators, and the audit trail."""

from __future__ import annotations

from typing import Any

from astrovault import people
from astrovault.audit import list_audit
from astrovault.cli_registry import _page
from astrovault.declarations import (
    INSTITUTION_STATUSES,
    INVESTIGATOR_ROLES,
    INVESTIGATOR_STATUSES,
)


def register_people(subparsers: Any) -> None:
    _institutions(subparsers)
    _investigators(subparsers)
    _audit(subparsers)


def _institutions(subparsers: Any) -> None:
    group = subparsers.add_parser("institution", help="institutions").add_subparsers(
        dest="action", required=True
    )
    create = group.add_parser("create", help="register an institution")
    create.add_argument("code")
    create.add_argument("--name", required=True)
    create.add_argument("--country", default="")
    create.add_argument("--contact-email", default="", dest="contact_email")
    create.set_defaults(
        mutating=True,
        handler=lambda store, a: (
            people.create_institution(
                store,
                actor=a.actor,
                code=a.code,
                name=a.name,
                country=a.country,
                contact_email=a.contact_email,
            ),
            "row",
        ),
    )
    show = group.add_parser("show", help="show one institution")
    show.add_argument("code")
    show.set_defaults(
        mutating=False, handler=lambda store, a: (people.get_institution(store, a.code), "row")
    )
    listing = group.add_parser("list", help="list institutions")
    _page(listing)
    listing.set_defaults(
        mutating=False,
        handler=lambda store, a: (
            people.list_institutions(
                store, status=a.status, search=a.search, limit=a.limit, offset=a.offset
            ),
            "rows",
        ),
    )
    status = group.add_parser("status", help="change an institution status")
    status.add_argument("code")
    status.add_argument("status", choices=INSTITUTION_STATUSES)
    status.set_defaults(
        mutating=True,
        handler=lambda store, a: (
            people.set_institution_status(store, actor=a.actor, code=a.code, status=a.status),
            "row",
        ),
    )


def _investigators(subparsers: Any) -> None:
    group = subparsers.add_parser("investigator", help="investigators").add_subparsers(
        dest="action", required=True
    )
    create = group.add_parser("create", help="register an investigator")
    create.add_argument("code")
    create.add_argument("--institution", required=True, dest="institution_code")
    create.add_argument("--name", required=True, dest="full_name")
    create.add_argument("--email", required=True)
    create.add_argument("--role", default="co-investigator", choices=INVESTIGATOR_ROLES)
    create.set_defaults(
        mutating=True,
        handler=lambda store, a: (
            people.create_investigator(
                store,
                actor=a.actor,
                code=a.code,
                institution_code=a.institution_code,
                full_name=a.full_name,
                email=a.email,
                role=a.role,
            ),
            "row",
        ),
    )
    show = group.add_parser("show", help="show one investigator")
    show.add_argument("code")
    show.set_defaults(
        mutating=False,
        handler=lambda store, a: (people.get_investigator(store, a.code), "row"),
    )
    listing = group.add_parser("list", help="list investigators")
    _page(listing)
    listing.add_argument("--institution", default=None, dest="institution_code")
    listing.set_defaults(
        mutating=False,
        handler=lambda store, a: (
            people.list_investigators(
                store,
                status=a.status,
                institution_code=a.institution_code,
                search=a.search,
                limit=a.limit,
                offset=a.offset,
            ),
            "rows",
        ),
    )
    status = group.add_parser("status", help="change an investigator status")
    status.add_argument("code")
    status.add_argument("status", choices=INVESTIGATOR_STATUSES)
    status.set_defaults(
        mutating=True,
        handler=lambda store, a: (
            people.set_investigator_status(store, actor=a.actor, code=a.code, status=a.status),
            "row",
        ),
    )


def _audit(subparsers: Any) -> None:
    group = subparsers.add_parser("audit", help="audit trail").add_subparsers(
        dest="action", required=True
    )
    listing = group.add_parser("list", help="list audit entries, newest first")
    listing.add_argument("--actor-filter", default=None, dest="actor_filter")
    listing.add_argument("--entity", default=None)
    listing.add_argument("--entity-id", default=None, dest="entity_id")
    listing.add_argument("--limit", type=int, default=100)
    listing.add_argument("--offset", type=int, default=0)
    listing.set_defaults(
        mutating=False,
        handler=lambda store, a: (
            list_audit(
                store,
                actor=a.actor_filter,
                entity=a.entity,
                entity_id=a.entity_id,
                limit=a.limit,
                offset=a.offset,
            ),
            "rows",
        ),
    )
