"""Publications: registry, stage dates, identifiers, citations (migration 19).

Hand-computed expectations: the editorial chain drafted 2027-01-10,
submitted 2027-02-01, in review 2027-02-15, accepted 2027-05-01,
published 2027-08-01 stamps each stage column; any stage date before
its predecessors is refused. Citation snapshots 10 -> 25 -> 25 -> 20
(correction) move the stored count and report deltas +10/+15/0/-5.
"""

from astrovault import publication_citations as citations
from astrovault import publications
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, factory, raises_code

make_publication = factory(
    publications.create_publication,
    {
        "code": "pub-1",
        "title": "Transits of a Distant World",
        "kind": "journal-article",
        "journal": "Journal of Examples",
        "drafted_on": "2027-01-10",
    },
)


def advance(store: Store, code: str, *stages: tuple[str, str]) -> dict:  # type: ignore[type-arg]
    row = {}
    for status, on_date in stages:
        row = publications.set_publication_status(
            store, actor=ACTOR, code=code, status=status, on_date=on_date
        )
    return row


def test_create_get_list_and_defaults(store: Store) -> None:
    created = make_publication(store, doi="10.12345/example.1", arxiv_id="2401.01234")
    assert created["status"] == "draft" and created["citation_count"] == 0
    assert created["impact_bearing"] is False
    assert created["stage_dates"]["draft"] == "2027-01-10"
    assert created["stage_dates"]["published"] is None
    shown = publications.get_publication(store, "pub-1")
    assert shown["author_count"] == 0 and shown["linked_proposals"] == 0
    make_publication(store, "pub-2", kind="preprint", journal="", year=2027)
    rows, total = publications.list_publications(store, kind="preprint")
    assert total == 1 and rows[0]["code"] == "pub-2"
    rows, total = publications.list_publications(store, year=2027)
    assert total == 1
    with raises_code(NotFoundError, "publication_not_found", exit_code=1):
        publications.get_publication(store, "pub-ghost")
    with raises_code(ConflictError, "publication_exists"):
        make_publication(store)
    with raises_code(ValidationError, "invalid_choice"):
        make_publication(store, "pub-3", kind="blog-post")
    with raises_code(ValidationError, "out_of_range"):
        make_publication(store, "pub-3", year=1800)
    with raises_code(ValidationError, "blank_field"):
        make_publication(store, "pub-3", title="  ")


def test_identifier_shapes_and_uniqueness(store: Store) -> None:
    make_publication(store, doi="10.12345/example.1", arxiv_id="astro-ph/9901234v2")
    with raises_code(ConflictError, "doi_taken"):
        make_publication(store, "pub-2", doi="10.12345/example.1")
    with raises_code(ConflictError, "arxiv_id_taken"):
        make_publication(store, "pub-2", arxiv_id="astro-ph/9901234v2")
    for bad in ("doi:10.12345/x", "10.123/x", "https://doi.org/10.12345/x"):
        with raises_code(ValidationError, "invalid_doi"):
            make_publication(store, "pub-2", doi=bad)
    for bad in ("arXiv:2401.01234", "2413.01234", "2401.123", "astro-ph/990123"):
        with raises_code(ValidationError, "invalid_arxiv_id"):
            make_publication(store, "pub-2", arxiv_id=bad)
    legacy = make_publication(store, "pub-2", arxiv_id="math.GT/0309136")
    assert legacy["arxiv_id"] == "math.GT/0309136"
    # Many publications may have neither identifier.
    assert make_publication(store, "pub-3")["doi"] is None


def test_update_publication(store: Store) -> None:
    make_publication(store, doi="10.12345/example.1", year=2027)
    make_publication(store, "pub-2", doi="10.12345/example.2")
    updated = publications.update_publication(
        store, actor=ACTOR, code="pub-1", title="A Better Title", journal=""
    )
    assert updated["title"] == "A Better Title" and updated["journal"] == ""
    assert updated["year"] == 2027  # untouched fields stay
    cleared = publications.update_publication(
        store, actor=ACTOR, code="pub-1", doi="", arxiv_id="", clear_year=True
    )
    assert cleared["doi"] is None and cleared["year"] is None
    with raises_code(ConflictError, "doi_taken"):
        publications.update_publication(store, actor=ACTOR, code="pub-1", doi="10.12345/example.2")
    with raises_code(ValidationError, "no_changes"):
        publications.update_publication(store, actor=ACTOR, code="pub-1")
    with raises_code(ValidationError, "ambiguous_quantity"):
        publications.update_publication(
            store, actor=ACTOR, code="pub-1", year=2028, clear_year=True
        )
    with raises_code(ValidationError, "invalid_doi"):
        publications.update_publication(store, actor=ACTOR, code="pub-1", doi="nope")


def test_lifecycle_stage_dates_and_ordering(store: Store) -> None:
    make_publication(store)
    with raises_code(StateError, "invalid_transition"):
        advance(store, "pub-1", ("accepted", "2027-02-01"))
    with raises_code(StateError, "already_in_state"):
        advance(store, "pub-1", ("draft", "2027-01-11"))
    with raises_code(StateError, "stage_date_out_of_order"):
        advance(store, "pub-1", ("submitted", "2027-01-09"))  # before drafted
    row = advance(
        store,
        "pub-1",
        ("submitted", "2027-02-01"),
        ("in-review", "2027-02-15"),
    )
    assert row["submitted_on"] == "2027-02-01"
    assert row["review_started_on"] == "2027-02-15"
    with raises_code(StateError, "stage_date_out_of_order"):
        advance(store, "pub-1", ("accepted", "2027-02-14"))
    row = advance(store, "pub-1", ("accepted", "2027-05-01"))
    assert row["impact_bearing"] is True and row["year"] is None
    row = advance(store, "pub-1", ("published", "2027-08-01"))
    assert row["published_on"] == "2027-08-01"
    assert row["year"] == 2027  # filled from the publication date
    # Withdrawal from published records date and reason (retraction).
    row = publications.set_publication_status(
        store,
        actor=ACTOR,
        code="pub-1",
        status="withdrawn",
        on_date="2027-09-01",
        reason="retracted by the journal",
    )
    assert row["withdrawn_on"] == "2027-09-01"
    assert row["withdrawal_reason"] == "retracted by the journal"
    # Returning to draft clears the ended round's stage dates.
    row = advance(store, "pub-1", ("draft", "2027-10-01"))
    assert row["drafted_on"] == "2027-10-01"
    assert row["submitted_on"] is None and row["published_on"] is None
    assert row["withdrawal_reason"] == ""


def test_rejection_resubmission_and_year_kept(store: Store) -> None:
    make_publication(store, year=2028)  # issue year ahead of online year
    advance(store, "pub-1", ("submitted", "2027-02-01"), ("rejected", "2027-03-01"))
    with raises_code(StateError, "stage_date_out_of_order"):
        advance(store, "pub-1", ("submitted", "2027-02-15"))
    row = advance(store, "pub-1", ("submitted", "2027-04-01"))
    assert row["rejected_on"] is None and row["submitted_on"] == "2027-04-01"
    row = advance(store, "pub-1", ("accepted", "2027-06-01"), ("published", "2027-07-01"))
    assert row["year"] == 2028  # explicit year wins over published_on


def test_citation_snapshots_and_corrections(store: Store) -> None:
    make_publication(store)
    first = citations.record_citations(
        store,
        actor=ACTOR,
        code="pub-1",
        citation_count=10,
        source="ads",
        recorded_at="2027-09-01T00:00:00Z",
    )
    assert first["previous_citation_count"] == 0 and first["delta"] == 10
    second = citations.record_citations(
        store,
        actor=ACTOR,
        code="pub-1",
        citation_count=25,
        source="scopus",
        recorded_at="2027-10-01T00:00:00Z",
    )
    assert second["delta"] == 15
    equal = citations.record_citations(
        store,
        actor=ACTOR,
        code="pub-1",
        citation_count=25,
        source="ads",
        recorded_at="2027-11-01T00:00:00Z",
    )
    assert equal["delta"] == 0
    with raises_code(StateError, "citation_decrease_needs_correction"):
        citations.record_citations(
            store,
            actor=ACTOR,
            code="pub-1",
            citation_count=20,
            source="ads",
            recorded_at="2027-12-01T00:00:00Z",
        )
    corrected = citations.record_citations(
        store,
        actor=ACTOR,
        code="pub-1",
        citation_count=20,
        source="ads",
        recorded_at="2027-12-01T00:00:00Z",
        correction_reason="duplicate citing records merged",
    )
    assert corrected["delta"] == -5
    assert publications.get_publication(store, "pub-1")["citation_count"] == 20
    rows, total = citations.list_citation_snapshots(store, "pub-1")
    assert total == 4
    assert [row["citation_count"] for row in rows] == [20, 25, 25, 10]
    with raises_code(StateError, "snapshot_out_of_order"):
        citations.record_citations(
            store,
            actor=ACTOR,
            code="pub-1",
            citation_count=21,
            source="ads",
            recorded_at="2027-11-15T00:00:00Z",
        )
    with raises_code(ValidationError, "invalid_choice"):
        citations.record_citations(
            store, actor=ACTOR, code="pub-1", citation_count=21, source="twitter"
        )
    with raises_code(ValidationError, "out_of_range"):
        citations.record_citations(
            store, actor=ACTOR, code="pub-1", citation_count=-1, source="ads"
        )
    with raises_code(NotFoundError, "publication_not_found"):
        citations.list_citation_snapshots(store, "pub-ghost")
