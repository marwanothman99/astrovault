"""Bibliography export/import: sorting, round-trip, entry errors.

Export order is first author, then year, then title; only accepted
and published papers appear. Import rolls the whole file back by
default, commits valid entries with skip_invalid, and refuses
duplicate keys/DOIs as entry errors.
"""

from pathlib import Path

from astrovault import bibliography, publications
from astrovault import publication_authors as authors
from astrovault.store import Store
from tests.conftest import ACTOR
from tests.test_publications import advance, make_publication


def seed_bibliography(store: Store) -> None:
    make_publication(
        store,
        title="Zebra & {Friends}: 100% Coverage",
        doi="10.12345/example.1",
        arxiv_id="2401.01234",
        year=2027,
    )
    authors.add_author(store, actor=ACTOR, code="pub-1", external_name="Doe, Jane")
    authors.add_author(store, actor=ACTOR, code="pub-1", external_name="Smith, John")
    advance(
        store,
        "pub-1",
        ("submitted", "2027-02-01"),
        ("accepted", "2027-05-01"),
        ("published", "2027-08-01"),
    )
    make_publication(
        store,
        "pub-2",
        title="Alpha Results",
        kind="preprint",
        year=2026,
        drafted_on="2026-01-10",
    )
    authors.add_author(store, actor=ACTOR, code="pub-2", external_name="Doe, Jane")
    advance(store, "pub-2", ("submitted", "2026-03-01"), ("accepted", "2026-04-01"))
    make_publication(store, "pub-3", title="Draft Secrets", year=2027)
    authors.add_author(store, actor=ACTOR, code="pub-3", external_name="Aardvark, Ann")


def test_export_sorted_escaped_impact_only(store: Store) -> None:
    seed_bibliography(store)
    text = bibliography.export_bibliography(store)
    assert "pub-3" not in text  # draft excluded
    assert text.index("@misc{pub-2") < text.index("@article{pub-1")  # Doe 2026 first
    assert r"title = {Zebra \& \{Friends\}: 100\% Coverage}" in text
    assert "author = {Doe, Jane and Smith, John}" in text
    assert "eprint = {2401.01234}" in text
    assert "archivePrefix = {arXiv}" in text
    only_preprints = bibliography.export_bibliography(store, kind="preprint")
    assert "pub-1" not in only_preprints and "pub-2" in only_preprints
    by_year = bibliography.export_bibliography(store, year=2027)
    assert "pub-2" not in by_year


def test_export_import_round_trip(store: Store, tmp_path: Path) -> None:
    seed_bibliography(store)
    text = bibliography.export_bibliography(store)
    source = tmp_path / "refs.bib"
    source.write_text(text, encoding="utf-8")
    # Importing over the same codes fails per entry and rolls back.
    report = bibliography.import_bibliography(store, actor=ACTOR, path=str(source))
    assert report["failed"] == 2 and report["applied"] == 0
    failures = report["failures"]
    assert isinstance(failures, list)
    assert {failure["error"] for failure in failures} == {"publication_exists"}


def test_import_into_fresh_store(store: Store, tmp_path: Path) -> None:
    source = tmp_path / "refs.bib"
    source.write_text(
        "@article{Doe2027,\n"
        "  author = {Doe, Jane and Smith, John},\n"
        "  title = {Transits \\& Tales},\n"
        "  journal = {Journal of Examples},\n"
        "  year = {2027}, month = {8},\n"
        "  doi = {10.12345/example.1},\n"
        "  eprint = {2401.01234}, archivePrefix = {arXiv},\n"
        "}\n"
        "@phdthesis{lee2026, author = {Lee, Kim}, title = {A Thesis},\n"
        "  school = {Example University}, year = {2026}}\n",
        encoding="utf-8",
    )
    dry = bibliography.import_bibliography(store, actor=ACTOR, path=str(source), dry_run=True)
    assert dry["would_apply"] == 2 and dry["applied"] == 0 and dry["failed"] == 0
    assert publications.list_publications(store)[1] == 0
    report = bibliography.import_bibliography(store, actor=ACTOR, path=str(source))
    assert report["applied"] == 2 and report["created"] == ["doe2027", "lee2026"]
    imported = publications.get_publication(store, "doe2027")
    assert imported["status"] == "published"
    assert imported["published_on"] == "2027-08-01"
    assert imported["title"] == "Transits & Tales"
    assert imported["arxiv_id"] == "2401.01234"
    rows, total = authors.list_authors(store, "doe2027")
    assert total == 2 and rows[0]["display_name"] == "Doe, Jane"
    thesis = publications.get_publication(store, "lee2026")
    assert thesis["kind"] == "thesis" and thesis["journal"] == "Example University"
    assert thesis["published_on"] is None  # year alone invents no date


def test_import_entry_errors_and_skip_invalid(store: Store, tmp_path: Path) -> None:
    source = tmp_path / "mixed.bib"
    source.write_text(
        "@article{good-1, title = {One}, year = {2027}, doi = {10.12345/a.1}}\n"
        "@article{good-1, title = {Duplicate key}, year = {2027}}\n"
        "@article{bad-doi, title = {Two}, doi = {10.12345/a.1}}\n"
        "@book{bad-type, title = {Three}}\n"
        "@article{no-title, year = {2027}}\n"
        "@article{bad-year, title = {Four}, year = {soon}}\n"
        "@article{bad:key, title = {Five}}\n",
        encoding="utf-8",
    )
    report = bibliography.import_bibliography(store, actor=ACTOR, path=str(source))
    assert report["total"] == 7 and report["applied"] == 0 and report["failed"] == 6
    failures = report["failures"]
    assert isinstance(failures, list)
    assert [failure["entry"] for failure in failures] == [2, 3, 4, 5, 6, 7]
    assert publications.list_publications(store)[1] == 0  # rolled back
    partial = bibliography.import_bibliography(
        store, actor=ACTOR, path=str(source), skip_invalid=True
    )
    assert partial["applied"] == 1 and partial["failed"] == 6
    assert publications.get_publication(store, "good-1")["title"] == "One"
