"""Authorship: order uniqueness, corresponding flags, atomic reorder.

Byline built as pi-1 (order 1, corresponding), external Jane Doe
(order 2), co-1 (order 3, also corresponding — multiple corresponding
authors are recorded, not refused). Reorder [3rd, 1st, 2nd] rewrites
orders 1..3 atomically; a non-permutation leaves the byline intact.
"""

from astrovault import publication_authors as authors
from astrovault.errors import ConflictError, NotFoundError, ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code
from tests.test_publications import make_publication


def seed_byline(store: Store) -> list[int]:
    make_publication(store)
    first = authors.add_author(
        store, actor=ACTOR, code="pub-1", investigator_code="pi-1", corresponding=True
    )
    second = authors.add_author(store, actor=ACTOR, code="pub-1", external_name="Jane Doe")
    third = authors.add_author(
        store, actor=ACTOR, code="pub-1", investigator_code="co-1", corresponding=True
    )
    return [int(first["id"]), int(second["id"]), int(third["id"])]


def test_add_author_defaults_and_display(people_store: Store) -> None:
    ids = seed_byline(people_store)
    rows, total = authors.list_authors(people_store, "pub-1")
    assert total == 3
    assert [row["id"] for row in rows] == ids
    assert [row["author_order"] for row in rows] == [1, 2, 3]
    assert rows[0]["display_name"] == "Person pi-1"
    assert rows[0]["institution_code"] == "astro-inst"  # investigator default
    assert rows[0]["institution_name"] == "Astronomy Institute"
    assert rows[1]["display_name"] == "Jane Doe"
    assert rows[1]["institution_code"] is None
    assert [row["corresponding"] for row in rows] == [True, False, True]


def test_add_author_refusals(people_store: Store) -> None:
    seed_byline(people_store)
    with raises_code(ValidationError, "author_identity_ambiguous"):
        authors.add_author(people_store, actor=ACTOR, code="pub-1")
    with raises_code(ValidationError, "author_identity_ambiguous"):
        authors.add_author(
            people_store,
            actor=ACTOR,
            code="pub-1",
            investigator_code="rev-1",
            external_name="Rue",
        )
    with raises_code(ConflictError, "author_exists"):
        authors.add_author(people_store, actor=ACTOR, code="pub-1", investigator_code="pi-1")
    with raises_code(ConflictError, "author_exists"):
        authors.add_author(people_store, actor=ACTOR, code="pub-1", external_name="jane doe")
    with raises_code(ConflictError, "author_order_taken"):
        authors.add_author(
            people_store,
            actor=ACTOR,
            code="pub-1",
            external_name="New Person",
            author_order=2,
        )
    with raises_code(NotFoundError, "investigator_not_found"):
        authors.add_author(people_store, actor=ACTOR, code="pub-1", investigator_code="ghost-1")
    with raises_code(NotFoundError, "institution_not_found"):
        authors.add_author(
            people_store,
            actor=ACTOR,
            code="pub-1",
            external_name="New Person",
            institution_code="ghost-inst",
        )
    with raises_code(ValidationError, "out_of_range"):
        authors.add_author(
            people_store,
            actor=ACTOR,
            code="pub-1",
            external_name="New Person",
            author_order=0,
        )
    with raises_code(NotFoundError, "publication_not_found"):
        authors.list_authors(people_store, "pub-ghost")
    # Explicit free order is honoured, gaps and all.
    late = authors.add_author(
        people_store,
        actor=ACTOR,
        code="pub-1",
        external_name="Late Author",
        author_order=10,
    )
    assert late["author_order"] == 10
    appended = authors.add_author(
        people_store, actor=ACTOR, code="pub-1", external_name="Last Author"
    )
    assert appended["author_order"] == 11


def test_reorder_authors_atomic(people_store: Store) -> None:
    ids = seed_byline(people_store)
    rows, total = authors.reorder_authors(
        people_store, actor=ACTOR, code="pub-1", order=f"{ids[2]},{ids[0]},{ids[1]}"
    )
    assert total == 3
    assert [row["id"] for row in rows] == [ids[2], ids[0], ids[1]]
    assert [row["author_order"] for row in rows] == [1, 2, 3]
    for bad in (f"{ids[0]},{ids[1]}", f"{ids[0]},{ids[0]},{ids[1]}", "x,y", ""):
        with raises_code(ValidationError, "invalid_author_order"):
            authors.reorder_authors(people_store, actor=ACTOR, code="pub-1", order=bad)
    rows, _ = authors.list_authors(people_store, "pub-1")
    assert [row["id"] for row in rows] == [ids[2], ids[0], ids[1]]  # intact
    rows, _ = authors.reorder_authors(people_store, actor=ACTOR, code="pub-1", order=ids)
    assert [row["author_order"] for row in rows] == [1, 2, 3]


def test_update_and_remove_author(people_store: Store) -> None:
    ids = seed_byline(people_store)
    updated = authors.update_author(
        people_store,
        actor=ACTOR,
        code="pub-1",
        author_id=ids[1],
        corresponding=True,
        institution_code="astro-inst",
    )
    assert updated["corresponding"] is True
    assert updated["institution_name"] == "Astronomy Institute"
    cleared = authors.update_author(
        people_store,
        actor=ACTOR,
        code="pub-1",
        author_id=ids[1],
        clear_institution=True,
    )
    assert cleared["institution_code"] is None
    with raises_code(ValidationError, "no_changes"):
        authors.update_author(people_store, actor=ACTOR, code="pub-1", author_id=ids[1])
    with raises_code(ValidationError, "ambiguous_quantity"):
        authors.update_author(
            people_store,
            actor=ACTOR,
            code="pub-1",
            author_id=ids[1],
            institution_code="astro-inst",
            clear_institution=True,
        )
    with raises_code(NotFoundError, "author_not_found"):
        authors.update_author(
            people_store, actor=ACTOR, code="pub-1", author_id=9999, corresponding=True
        )
    removed = authors.remove_author(people_store, actor=ACTOR, code="pub-1", author_id=ids[1])
    assert removed["removed"] is True and removed["display_name"] == "Jane Doe"
    rows, total = authors.list_authors(people_store, "pub-1")
    assert total == 2
    assert [row["author_order"] for row in rows] == [1, 3]  # gap kept
    with raises_code(NotFoundError, "author_not_found"):
        authors.remove_author(people_store, actor=ACTOR, code="pub-1", author_id=ids[1])
