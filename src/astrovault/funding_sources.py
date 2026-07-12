"""Funding sources: who pays for grants.

A source is a government agency, foundation, industry partner, the
observatory itself (``internal``), or an in-kind contributor. Closing
a source is refused while it still has draft or active grants, so a
live award never loses its funder record from under it; reopening is
allowed (a closed source may fund again).
"""

from __future__ import annotations

from astrovault import validation_text as vt
from astrovault import vocab_funding_releases as vf
from astrovault.errors import state
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.registry_write import coded_values
from astrovault.store import Row, Store

_insert = inserter("funding_sources", "funding_source")


def create_funding_source(
    store: Store,
    *,
    actor: str,
    code: str,
    contact_email: str,
    name: str,
    kind: str,
    notes: str = "",
) -> Row:
    actor, code = vt.require_actor_code(actor, code)
    values = coded_values(
        code,
        contact_email=vt.require_email(contact_email, "contact_email").lower(),
        name=vt.require_text(name, "name"),
        kind=vt.require_choice(kind, vf.FUNDING_SOURCE_KINDS, "kind"),
        notes=vt.optional_text(notes, "notes"),
    )
    return _insert(store, values, actor, kind=values["kind"], name=values["name"])


def _guard_source_close(store: Store, source: Row, status: str) -> None:
    if status != "closed":
        return
    row = store.query_one(
        "SELECT COUNT(*) AS n FROM grants WHERE source_code = ? " "AND status IN (?, ?)",
        (source["code"], *vf.GRANT_LIVE_STATUSES),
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
    vf.FUNDING_SOURCE_STATUSES,
    vf.FUNDING_SOURCE_TRANSITIONS,
    ("code", "name", "contact_email", "notes"),
    filters=(("kind", vf.FUNDING_SOURCE_KINDS),),
    guard=_guard_source_close,
)


def funding_summary(store: Store) -> Row:
    """Every funding source with its grant book at a glance.

    One grouped left join: grant counts split by live (draft/active)
    versus finished (completed/terminated), award cents, and counted
    spent cents (approved + reimbursed) per source. Sources with no
    grants yet report zeros, never vanish.
    """
    rows = store.query(
        "SELECT f.*, "
        "COALESCE(g.grant_count, 0) AS grant_count, "
        "COALESCE(g.live_grants, 0) AS live_grants, "
        "COALESCE(g.finished_grants, 0) AS finished_grants, "
        "COALESCE(g.award_cents, 0) AS award_cents, "
        "COALESCE(e.spent_cents, 0) AS spent_cents, "
        "COALESCE(e.pending_cents, 0) AS pending_cents "
        "FROM funding_sources f "
        "LEFT JOIN (SELECT source_code, COUNT(*) AS grant_count, "
        "SUM(status IN ('draft', 'active')) AS live_grants, "
        "SUM(status IN ('completed', 'terminated')) AS finished_grants, "
        "SUM(total_amount_cents) AS award_cents "
        "FROM grants GROUP BY source_code) g ON g.source_code = f.code "
        "LEFT JOIN (SELECT gr.source_code AS source_code, "
        "COALESCE(SUM(CASE WHEN ex.status IN ('approved', 'reimbursed') "
        "THEN ex.amount_cents END), 0) AS spent_cents, "
        "COALESCE(SUM(CASE WHEN ex.status = 'recorded' "
        "THEN ex.amount_cents END), 0) AS pending_cents "
        "FROM expenditures ex JOIN grants gr ON gr.code = ex.grant_code "
        "GROUP BY gr.source_code) e ON e.source_code = f.code "
        "ORDER BY f.kind, f.code"
    )
    return {
        "source_count": len(rows),
        "active_sources": sum(1 for row in rows if row["status"] == "active"),
        "award_cents": sum(int(row["award_cents"]) for row in rows),
        "spent_cents": sum(int(row["spent_cents"]) for row in rows),
        "pending_cents": sum(int(row["pending_cents"]) for row in rows),
        "sources": rows,
    }
