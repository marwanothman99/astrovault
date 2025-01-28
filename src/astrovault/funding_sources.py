"""Funding sources: who pays for grants.

A source is a government agency, foundation, industry partner, the
observatory itself (``internal``), or an in-kind contributor. Closing
a source is refused while it still has draft or active grants, so a
live award never loses its funder record from under it; reopening is
allowed (a closed source may fund again).
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import (
    FUNDING_SOURCE_KINDS,
    FUNDING_SOURCE_STATUSES,
    FUNDING_SOURCE_TRANSITIONS,
    GRANT_LIVE_STATUSES,
)
from astrovault.errors import state
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.store import Row, Store

_insert = inserter("funding_sources", "funding_source")


def create_funding_source(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    kind: str,
    contact_email: str,
    notes: str = "",
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    values = rc.coded_values(
        code,
        "active",
        name=v.require_text(name, "name"),
        kind=v.require_choice(kind, FUNDING_SOURCE_KINDS, "kind"),
        contact_email=v.require_email(contact_email, "contact_email").lower(),
        notes=v.optional_text(notes, "notes"),
    )
    with store.transaction():
        rc.ensure_absent(store, "funding_sources", code, "funding_source")
        return _insert(store, values, actor, kind=values["kind"], name=values["name"])


def _guard_source_close(store: Store, source: Row, status: str) -> None:
    if status != "closed":
        return
    placeholders = ", ".join("?" for _ in GRANT_LIVE_STATUSES)
    row = store.query_one(
        f"SELECT COUNT(*) AS n FROM grants WHERE source_code = ? "  # noqa: S608
        f"AND status IN ({placeholders})",
        (source["code"], *GRANT_LIVE_STATUSES),
    )
    live = int(row["n"]) if row else 0
    if live:
        raise state(
            "funding_source_has_live_grants",
            f"funding source {source['code']} still has {live} draft/active "
            "grant(s); complete or terminate them before closing it",
        )


(
    get_funding_source,
    list_funding_sources,
    set_funding_source_status,
) = entity_shapes(
    "funding_sources",
    "funding_source",
    FUNDING_SOURCE_STATUSES,
    FUNDING_SOURCE_TRANSITIONS,
    ("code", "name", "contact_email", "notes"),
    filters=(("kind", FUNDING_SOURCE_KINDS),),
    guard=_guard_source_close,
)
