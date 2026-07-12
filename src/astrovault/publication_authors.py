"""Authorship: ordered bylines, corresponding flags, atomic reorder.

An author row is one byline entry: a registered investigator or an
external name, an explicit order unique within the publication, a
corresponding flag (multiple corresponding authors are allowed and
recorded — see ``vocab_publications``), and an optional affiliation
institution that defaults to the investigator's own institution for
registered authors. Adding without an order appends after the
current last author; adding at an occupied order is a conflict
naming the holder, never a silent shuffle, because byline order is
a scholarly claim. Reordering is the deliberate act: one command
states the full new order as author ids and rewrites every order in
one transaction (through a staging range above the current maximum, so the unique
index never sees a transient collision). Removing an author leaves
a gap in the orders — the remaining orders are still the recorded
claim, and a reorder compacts them when the operator chooses.
"""

from __future__ import annotations

from sqlite3 import IntegrityError

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault.errors import conflict, missing, refuse
from astrovault.registry_list import paged_rows
from astrovault.registry_write import add_notes_change, insert_audited_row, now_text, require_changes
from astrovault.store import Row, Store
from astrovault.vocab_publications import MAX_AUTHOR_ORDER

_SELECT = (
    "SELECT a.*, i.full_name AS investigator_name, "
    "inst.name AS institution_name FROM publication_authors a "
    "LEFT JOIN investigators i ON i.code = a.investigator_code "
    "LEFT JOIN institutions inst ON inst.code = a.institution_code"
)


def _enrich(row: Row) -> Row:
    row["display_name"] = row["investigator_name"] or row["external_name"]
    row["corresponding"] = bool(row["corresponding"])
    return row


def _max_order(store: Store, code: str) -> int:
    """Highest current author order on a publication (0 when none)."""
    top = store.query_one(
        "SELECT COALESCE(MAX(author_order), 0) AS top FROM publication_authors "
        "WHERE publication_code = ?",
        (code,),
    )
    assert top is not None  # noqa: S101 - aggregate always returns a row
    return int(top["top"])


def _fetch_author(store: Store, publication_code: str, author_id: int) -> Row:
    row = store.query_one(
        f"{_SELECT} WHERE a.publication_code = ? AND a.id = ?", (publication_code, author_id)
    )
    if row is None:
        raise missing(
            "author_not_found", f"author {author_id} not found on publication {publication_code}"
        )
    return _enrich(row)


def list_authors(
    store: Store, code: str, limit: int = 100, offset: int = 0
) -> tuple[list[Row], int]:
    """One publication's byline in order; publication verified first."""
    code = vt.require_code(code)
    store.fetch("publications", code, "publication")
    rows, total = paged_rows(
        store,
        select="a.*, i.full_name AS investigator_name, inst.name AS institution_name",
        from_sql=(
            "FROM publication_authors a "
            "LEFT JOIN investigators i ON i.code = a.investigator_code "
            "LEFT JOIN institutions inst ON inst.code = a.institution_code"
        ),
        where="WHERE a.publication_code = :code",
        params={"code": code},
        order_by="a.author_order, a.id",
        page=(limit, offset),
    )
    return [_enrich(row) for row in rows], total


def add_author(
    store: Store,
    *,
    actor: str,
    code: str,
    investigator_code: str | None = None,
    external_name: str = "",
    author_order: int | None = None,
    corresponding: bool = False,
    institution_code: str | None = None,
    notes: str = "",
) -> Row:
    """Add one author; exactly one of investigator/external name."""
    actor, code = vt.require_actor_code(actor, code)
    investigator_code = vt.optional_code(investigator_code, "investigator_code")
    external_name = vt.optional_text(external_name, "external_name", max_length=500)
    if bool(investigator_code) == bool(external_name):
        raise refuse(
            "author_identity_ambiguous", "give exactly one of investigator_code or external_name"
        )
    order = vn.optional_int(author_order, "author_order", minimum=1, maximum=MAX_AUTHOR_ORDER)
    institution_code = vt.optional_code(institution_code, "institution_code")
    notes = vt.optional_text(notes, "notes")
    with store.transaction():
        store.fetch("publications", code, "publication")
        if investigator_code is not None:
            investigator = store.fetch("investigators", investigator_code, "investigator")
            if institution_code is None:
                institution_code = str(investigator["institution_code"])
            duplicate = store.query_one(
                "SELECT id, author_order FROM publication_authors "
                "WHERE publication_code = ? AND investigator_code = ?",
                (code, investigator_code),
            )
            if duplicate is not None:
                raise conflict(
                    "author_exists",
                    f"investigator {investigator_code} is already author "
                    f"{duplicate['author_order']} on publication {code}",
                )
        else:
            duplicate = store.query_one(
                "SELECT id, author_order FROM publication_authors "
                "WHERE publication_code = ? AND lower(external_name) = lower(?)",
                (code, external_name),
            )
            if duplicate is not None:
                raise conflict(
                    "author_exists",
                    f"external author {external_name!r} is already author "
                    f"{duplicate['author_order']} on publication {code}",
                )
        if institution_code is not None:
            store.fetch("institutions", institution_code, "institution")
        if order is None:
            order = _max_order(store, code) + 1
        else:
            holder = store.query_one(
                "SELECT id FROM publication_authors "
                "WHERE publication_code = ? AND author_order = ?",
                (code, order),
            )
            if holder is not None:
                raise conflict(
                    "author_order_taken",
                    f"author order {order} on publication {code} is held by "
                    f"author {holder['id']}",
                )
        try:
            row = insert_audited_row(
                store,
                "publication_authors",
                {
                    "publication_code": code,
                    "investigator_code": investigator_code,
                    "external_name": external_name,
                    "author_order": order,
                    "corresponding": 1 if corresponding else 0,
                    "institution_code": institution_code,
                    "notes": notes,
                },
                actor,
                "publication_author.add",
                publication_code=code,
                author_order=order,
                investigator_code=investigator_code,
                external_name=external_name or None,
            )
        except IntegrityError as exc:
            raise conflict("author_conflict", f"author conflicts on {code}: {exc}") from exc
        return _fetch_author(store, code, int(row["id"]))


def update_author(
    store: Store,
    *,
    actor: str,
    code: str,
    author_id: int,
    corresponding: bool | None = None,
    institution_code: str | None = None,
    clear_institution: bool = False,
    notes: str | None = None,
) -> Row:
    """Change corresponding flag, affiliation, or notes of one author.

    Order changes go through :func:`reorder_authors` only, so a
    byline shuffle is always one deliberate, audited act.
    """
    actor, code = vt.require_actor_code(actor, code)
    author_id = vn.require_id(author_id, "author_id")
    if clear_institution and institution_code is not None:
        raise refuse("ambiguous_quantity", "give only one of institution or clear_institution")
    institution_code = vt.optional_code(institution_code, "institution_code")
    changes: dict[str, object] = {}
    if corresponding is not None:
        changes["corresponding"] = 1 if corresponding else 0
    if clear_institution:
        changes["institution_code"] = None
    elif institution_code is not None:
        changes["institution_code"] = institution_code
    add_notes_change(changes, notes)
    require_changes(changes)
    with store.transaction():
        store.fetch("publications", code, "publication")
        _fetch_author(store, code, author_id)
        if institution_code is not None:
            store.fetch("institutions", institution_code, "institution")
        changes["updated_at"] = now_text()
        current = _fetch_author(store, code, author_id)
        merged = {**current, **changes}
        store.conn.execute(
            "UPDATE publication_authors SET corresponding = ?, "
            "institution_code = ?, notes = ?, updated_at = ? WHERE id = ?",
            (
                merged["corresponding"],
                merged["institution_code"],
                merged["notes"],
                merged["updated_at"],
                author_id,
            ),
        )
        store.audit_action(
            actor,
            "publication_author.update",
            str(author_id),
            publication_code=code,
            fields=sorted(changes),
        )
        return _fetch_author(store, code, author_id)


def remove_author(store: Store, *, actor: str, code: str, author_id: int) -> Row:
    """Remove one author; remaining orders keep their values (a gap)."""
    actor, code = vt.require_actor_code(actor, code)
    author_id = vn.require_id(author_id, "author_id")
    with store.transaction():
        store.fetch("publications", code, "publication")
        row = _fetch_author(store, code, author_id)
        store.conn.execute("DELETE FROM publication_authors WHERE id = ?", (author_id,))
        store.audit_action(
            actor,
            "publication_author.remove",
            str(author_id),
            publication_code=code,
            author_order=row["author_order"],
            display_name=row["display_name"],
        )
        row["removed"] = True
        return row


def parse_author_order(text: str) -> list[int]:
    """Parse a comma-separated author-id order (``3,1,2``)."""
    if not text or not text.strip() or len(text) > 4000:
        raise refuse("invalid_author_order", f"order must list author ids: {text!r}")
    ids: list[int] = []
    for part in text.split(","):
        stripped = part.strip()
        if not stripped.isdigit():
            raise refuse(
                "invalid_author_order", f"order must be comma-separated author ids: {text!r}"
            )
        ids.append(vn.require_id(int(stripped), "author_id"))
    return ids


def reorder_authors(
    store: Store, *, actor: str, code: str, order: str | list[int]
) -> tuple[list[Row], int]:
    """Rewrite the byline order atomically from a full id permutation.

    The stated ids must be exactly the publication's current author
    ids, each once; orders are rewritten 1..n in the stated sequence
    through negative staging values so the unique index never sees a
    transient collision. Returns the byline as :func:`list_authors`.
    """
    actor, code = vt.require_actor_code(actor, code)
    ids = parse_author_order(order) if isinstance(order, str) else list(order)
    ids = [vn.require_id(author_id, "author_id") for author_id in ids]
    if len(set(ids)) != len(ids):
        raise refuse("invalid_author_order", f"order repeats an author id: {ids}")
    with store.transaction():
        store.fetch("publications", code, "publication")
        current = [
            int(row["id"])
            for row in store.query(
                "SELECT id FROM publication_authors WHERE publication_code = ? "
                "ORDER BY author_order, id",
                (code,),
            )
        ]
        if sorted(ids) != sorted(current):
            raise refuse(
                "invalid_author_order",
                f"order must list exactly the author ids of {code}: "
                f"current {current}, given {ids}",
            )
        staging = _max_order(store, code) + len(ids) + 1
        for position, author_id in enumerate(ids, start=1):
            store.conn.execute(
                "UPDATE publication_authors SET author_order = ?, updated_at = ? " "WHERE id = ?",
                (staging + position, now_text(), author_id),
            )
        store.conn.execute(
            "UPDATE publication_authors SET author_order = author_order - ? "
            "WHERE publication_code = ? AND author_order > ?",
            (staging, code, staging),
        )
        store.audit_action(actor, "publication_author.reorder", code, order=ids, previous=current)
        return list_authors(store, code, limit=max(len(ids), 1))
