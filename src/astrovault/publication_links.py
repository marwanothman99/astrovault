"""Publication links and acknowledgement generation.

A publication links many-to-many to the proposals whose time it
used, the data products and releases it rests on, and the grants
that funded it. One declared table (``vocab_publications.
PUBLICATION_LINKS``) drives link, unlink, and the links report, so
the four kinds cannot drift: every link validates both codes,
refuses a duplicate pair as a conflict, and audits in the same
transaction as the insert. Unlinking a pair that is not linked is a
typed not-found, never a silent success.

The acknowledgement is generated deterministically from the links:
proposals as ``code (cycle)``, grants as ``code (source name)``,
facilities as the distinct site names and telescopes as the distinct
telescope names reached through linked proposals' allocations, each
sorted so identical records always produce identical text. A custom
template may use ``{publication}``, ``{title}``, ``{proposals}``,
``{grants}``, ``{facilities}``, and ``{telescopes}``; unknown
placeholders and malformed braces are validation errors. Missing
links do not block generation — the text renders "none recorded" —
but they are reported as warnings and the report's ``ok`` flag is
false, so the CLI exits 1: an acknowledgement with no proposal or
grant behind it is exactly the omission facility reporting exists
to catch.
"""

from __future__ import annotations

import sqlite3
import string
from collections.abc import Iterator
from contextlib import contextmanager

from astrovault import validation_text as vt
from astrovault import vocab_publications as vp
from astrovault.errors import conflict, missing, refuse
from astrovault.registry_write import insert_link_row
from astrovault.store import Row, Store

_PLACEHOLDERS = frozenset(
    {"publication", "title", "proposals", "grants", "facilities", "telescopes"}
)


def _spec(kind: str) -> tuple[str, str, str, str]:
    kind = vt.require_choice(kind, tuple(vp.PUBLICATION_LINKS), "link_kind")
    return vp.PUBLICATION_LINKS[kind]


@contextmanager
def _link_transaction(
    store: Store, code: str, kind: str, target_code: str
) -> Iterator[tuple[str, str, str, str]]:
    """Validate a link pair and fetch both ends inside one transaction."""
    table, target_table, label, column = _spec(kind)
    target_code = vt.require_code(target_code, column)
    with store.transaction():
        store.fetch("publications", code, "publication")
        store.fetch(target_table, target_code, label)
        yield table, label, column, target_code


# Closed mappings of literal SQL per link kind: no table or column
# identifier is interpolated. The kinds are exactly
# vocab_publications.PUBLICATION_LINKS.
_LINK_EXISTS_SQL = {
    "proposal": (
        "SELECT added_by, added_at FROM publication_proposals WHERE "
        "publication_code = ? AND proposal_code = ?"
    ),
    "product": (
        "SELECT added_by, added_at FROM publication_products WHERE "
        "publication_code = ? AND product_code = ?"
    ),
    "release": (
        "SELECT added_by, added_at FROM publication_releases WHERE "
        "publication_code = ? AND release_code = ?"
    ),
    "grant": (
        "SELECT added_by, added_at FROM publication_grants WHERE "
        "publication_code = ? AND grant_code = ?"
    ),
}
_LINK_DELETE_SQL = {
    "proposal": (
        "DELETE FROM publication_proposals WHERE publication_code = ? AND " "proposal_code = ?"
    ),
    "product": "DELETE FROM publication_products WHERE publication_code = ? AND product_code = ?",
    "release": "DELETE FROM publication_releases WHERE publication_code = ? AND release_code = ?",
    "grant": "DELETE FROM publication_grants WHERE publication_code = ? AND grant_code = ?",
}
_LINK_LIST_SQL = {
    "proposal": (
        "SELECT l.proposal_code AS code, p.title AS label, p.cycle_code "
        "AS detail, l.added_by, l.added_at FROM publication_proposals l "
        "JOIN proposals p ON p.code = l.proposal_code WHERE "
        "l.publication_code = ? ORDER BY l.proposal_code"
    ),
    "product": (
        "SELECT l.product_code AS code, p.product_type AS label, p.status "
        "AS detail, l.added_by, l.added_at FROM publication_products l "
        "JOIN data_products p ON p.code = l.product_code WHERE "
        "l.publication_code = ? ORDER BY l.product_code"
    ),
    "release": (
        "SELECT l.release_code AS code, p.name AS label, p.version_label "
        "AS detail, l.added_by, l.added_at FROM publication_releases l "
        "JOIN data_releases p ON p.code = l.release_code WHERE "
        "l.publication_code = ? ORDER BY l.release_code"
    ),
    "grant": (
        "SELECT l.grant_code AS code, p.title AS label, p.status AS "
        "detail, l.added_by, l.added_at FROM publication_grants l JOIN "
        "grants p ON p.code = l.grant_code WHERE l.publication_code = ? "
        "ORDER BY l.grant_code"
    ),
}


def link_publication(store: Store, *, actor: str, code: str, kind: str, target_code: str) -> Row:
    """Link one publication to one proposal/product/release/grant."""
    actor, code = vt.require_actor_code(actor, code)
    with _link_transaction(store, code, kind, target_code) as (table, label, column, target_code):
        existing = store.query_one(_LINK_EXISTS_SQL[kind], (code, target_code))
        if existing is not None:
            raise conflict(
                "publication_link_exists",
                f"publication {code} is already linked to {label} {target_code}",
            )
        try:
            insert_link_row(store, table, actor, publication_code=code, **{column: target_code})
        except sqlite3.IntegrityError as exc:
            raise conflict(
                "publication_link_exists",
                f"publication {code} is already linked to {label} {target_code}",
            ) from exc
        store.audit_action(actor, f"publication.link-{kind}", code, **{column: target_code})
        return {
            "publication_code": code,
            "kind": kind,
            column: target_code,
            "linked": True,
        }


def unlink_publication(store: Store, *, actor: str, code: str, kind: str, target_code: str) -> Row:
    """Remove one link; a pair that is not linked is not-found."""
    actor, code = vt.require_actor_code(actor, code)
    with _link_transaction(store, code, kind, target_code) as (table, label, column, target_code):
        cursor = store.conn.execute(_LINK_DELETE_SQL[kind], (code, target_code))
        if cursor.rowcount == 0:
            raise missing(
                "publication_link_not_found",
                f"publication {code} is not linked to {label} {target_code}",
            )
        store.audit_action(actor, f"publication.unlink-{kind}", code, **{column: target_code})
        return {
            "publication_code": code,
            "kind": kind,
            column: target_code,
            "linked": False,
        }


def publication_links(store: Store, code: str) -> dict[str, object]:
    """Every link of one publication, grouped by kind, code-sorted."""
    code = vt.require_code(code)
    store.fetch("publications", code, "publication")
    grouped: dict[str, object] = {"publication_code": code}
    total = 0
    for kind in vp.PUBLICATION_LINKS:
        rows = store.query(_LINK_LIST_SQL[kind], (code,))
        grouped[f"{kind}s"] = rows
        total += len(rows)
    grouped["total_links"] = total
    return grouped


def _joined(values: list[str]) -> str:
    return ", ".join(values) if values else "none recorded"


def acknowledgement(store: Store, code: str, template: str | None = None) -> dict[str, object]:
    """Deterministic acknowledgement text plus missing-link warnings."""
    code = vt.require_code(code)
    publication = store.fetch("publications", code, "publication")
    text_template = (
        vp.DEFAULT_ACKNOWLEDGEMENT_TEMPLATE
        if template is None
        else vt.require_text(template, "template", max_length=4000)
    )
    try:
        fields = {
            field
            for _literal, field, _spec, _conv in string.Formatter().parse(text_template)
            if field is not None
        }
    except ValueError as exc:
        raise refuse("invalid_template", f"malformed acknowledgement template: {exc}") from exc
    unknown = sorted(fields - _PLACEHOLDERS)
    if unknown:
        raise refuse(
            "invalid_template",
            f"unknown acknowledgement placeholder(s): {', '.join(unknown)}; "
            f"use {', '.join(sorted(_PLACEHOLDERS))}",
        )
    proposals = [
        f"{row['code']} ({row['cycle_code']})"
        for row in store.query(
            "SELECT p.code, p.cycle_code FROM publication_proposals l "
            "JOIN proposals p ON p.code = l.proposal_code "
            "WHERE l.publication_code = ? ORDER BY p.code",
            (code,),
        )
    ]
    grants = [
        f"{row['code']} ({row['source_name']})"
        for row in store.query(
            "SELECT g.code, s.name AS source_name FROM publication_grants l "
            "JOIN grants g ON g.code = l.grant_code "
            "JOIN funding_sources s ON s.code = g.source_code "
            "WHERE l.publication_code = ? ORDER BY g.code",
            (code,),
        )
    ]
    facilities = [
        str(row["name"])
        for row in store.query(
            "SELECT DISTINCT s.name FROM publication_proposals l "
            "JOIN allocations a ON a.proposal_code = l.proposal_code "
            "JOIN telescopes t ON t.code = a.telescope_code "
            "JOIN sites s ON s.code = t.site_code "
            "WHERE l.publication_code = ? ORDER BY s.name",
            (code,),
        )
    ]
    telescopes = [
        str(row["name"])
        for row in store.query(
            "SELECT DISTINCT t.name FROM publication_proposals l "
            "JOIN allocations a ON a.proposal_code = l.proposal_code "
            "JOIN telescopes t ON t.code = a.telescope_code "
            "WHERE l.publication_code = ? ORDER BY t.name",
            (code,),
        )
    ]
    warnings: list[str] = []
    if not proposals:
        warnings.append("no linked proposals")
    if not grants:
        warnings.append("no linked grants")
    if not facilities:
        warnings.append("no facility reached through linked proposal allocations")
    values = {
        "publication": code,
        "title": str(publication["title"]),
        "proposals": _joined(proposals),
        "grants": _joined(grants),
        "facilities": _joined(facilities),
        "telescopes": _joined(telescopes),
    }
    return {
        "publication_code": code,
        "acknowledgement": text_template.format(**values),
        "proposals": proposals,
        "grants": grants,
        "facilities": facilities,
        "telescopes": telescopes,
        "warnings": warnings,
        "ok": not warnings,
    }
