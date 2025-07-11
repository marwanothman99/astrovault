"""Publication edge refusals and parser corners.

Covers the branches the happy paths cannot reach: integrity-error
translation under a simulated concurrent writer (monkeypatched
insert raising the database's own error), bare-bones export, import
stage-date/month validation, and BibTeX scanner corners.
"""

import sqlite3
from pathlib import Path
from typing import Any

import pytest

from astrovault import bibliography, bibtex, publications
from astrovault import publication_authors as authors
from astrovault import publication_links as links
from astrovault.errors import ConflictError
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code
from tests.test_publications import advance, make_publication


def _raise_integrity(*_args: Any, **_kwargs: Any) -> Any:
    raise sqlite3.IntegrityError("UNIQUE constraint failed (simulated race)")


def test_integrity_errors_become_conflicts(
    people_store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_publication(people_store)
    monkeypatch.setattr(publications, "_insert", _raise_integrity)
    with raises_code(ConflictError, "identifier_taken"):
        make_publication(people_store, "pub-2")
    monkeypatch.undo()
    monkeypatch.setattr(publications.rc, "apply_update", _raise_integrity)
    with raises_code(ConflictError, "identifier_taken"):
        publications.update_publication(
            people_store, actor=ACTOR, code="pub-1", kind="report", notes="moved"
        )
    monkeypatch.undo()
    monkeypatch.setattr(authors.rc, "insert_audited_row", _raise_integrity)
    with raises_code(ConflictError, "author_conflict"):
        authors.add_author(
            people_store,
            actor=ACTOR,
            code="pub-1",
            investigator_code="pi-1",
            institution_code="astro-inst",
        )
    monkeypatch.undo()


def test_link_integrity_error_becomes_conflict(
    network_store: Store, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_publication(network_store)
    monkeypatch.setattr(links.rc, "insert_row", _raise_integrity)
    with raises_code(ConflictError, "publication_link_exists"):
        links.link_publication(
            network_store,
            actor=ACTOR,
            code="pub-1",
            kind="proposal",
            target_code="prop-1",
        )


def test_export_bare_accepted_publication(store: Store) -> None:
    make_publication(store, journal="")
    advance(store, "pub-1", ("submitted", "2027-02-01"), ("accepted", "2027-05-01"))
    text = bibliography.export_bibliography(store)
    assert text == ("@article{pub-1,\n" "  title = {Transits of a Distant World},\n" "}\n")


def test_import_stage_dates_and_arxiv_variants(store: Store, tmp_path: Path) -> None:
    source = tmp_path / "stages.bib"
    source.write_text(
        "@misc{pre-1, title = {Preprint}, arxivid = {2401.01234},\n"
        "  submitted = {2027-01-15}, accepted = {2027-03-01},\n"
        "  published = {2027-04-01}, year = {2027}}\n"
        "@article{other-1, title = {Other}, eprint = {12345},\n"
        "  archivePrefix = {PubMed}, year = {2027}}\n"
        "@article{bad-month, title = {Bad}, year = {2027}, month = {13}}\n"
        "@article{bad-order, title = {Bad}, submitted = {2027-05-01},\n"
        "  accepted = {2027-04-01}}\n",
        encoding="utf-8",
    )
    report = bibliography.import_bibliography(
        store, actor=ACTOR, path=str(source), skip_invalid=True
    )
    assert report["applied"] == 2 and report["failed"] == 2
    failures = report["failures"]
    assert isinstance(failures, list)
    assert [failure["error"] for failure in failures] == [
        "invalid_month",
        "stage_date_out_of_order",
    ]
    preprint = publications.get_publication(store, "pre-1")
    assert preprint["arxiv_id"] == "2401.01234"
    assert preprint["submitted_on"] == "2027-01-15"
    assert preprint["published_on"] == "2027-04-01"
    # A non-arXiv eprint is not an arXiv identifier.
    assert publications.get_publication(store, "other-1")["arxiv_id"] is None


def test_bibtex_scanner_corners() -> None:
    cases = [
        ("free text\n@article{a-1, title = {One}}\n", 1, []),
        ("@preamble{{ignored}}\n@article{a-1, title = {One}}", 1, []),
        ("@comment{never closed", 0, ["bibtex_entry_unterminated"]),
        ("@article a-1, title = {One}}", 0, ["bibtex_entry_malformed"]),
        ('@article{a-1, title = "never closed}', 0, ["bibtex_value_unterminated"]),
        ("@article{a-1, title = {never closed", 0, ["bibtex_value_unterminated"]),
        ("@article{a-1, title = }", 0, ["bibtex_value_unterminated"]),
        ("@string{broken}", 0, ["bibtex_string_malformed"]),
        ("@string{x = {unterminated", 0, ["bibtex_value_unterminated"]),
        ("@string{x = {v} trailing}", 0, ["bibtex_string_malformed"]),
        ('@article{a-1, title = "Braces {inside} quotes"}', 1, []),
        ("@article{a-1, title = {Escaped \\} brace}}", 1, []),
    ]
    for text, entry_count, codes in cases:
        entries, errors = bibtex.parse_bibtex(text)
        assert len(entries) == entry_count, text
        assert [error["error"] for error in errors] == codes, text


def test_remaining_branches(people_store: Store, monkeypatch: pytest.MonkeyPatch) -> None:
    make_publication(people_store, year=2027)
    updated = publications.update_publication(people_store, actor=ACTOR, code="pub-1", year=2028)
    assert updated["year"] == 2028
    author = authors.add_author(people_store, actor=ACTOR, code="pub-1", external_name="Doe, Jane")
    noted = authors.update_author(
        people_store,
        actor=ACTOR,
        code="pub-1",
        author_id=int(author["id"]),
        notes="equal contribution",
    )
    assert noted["notes"] == "equal contribution"
    entries, errors = bibtex.parse_bibtex(r"@comment{escaped \} brace}")
    assert entries == [] and errors == []

    def explode(self: Any) -> Any:
        raise RuntimeError("simulated scanner fault")

    monkeypatch.setattr(bibtex._Scanner, "parse", explode)
    entries, errors = bibtex.parse_bibtex("@article{a-1, title = {One}}")
    assert entries == [] and errors[0]["error"] == "bibtex_unparseable"
