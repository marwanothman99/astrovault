"""Publications metrics/health summary and the migration 19 upgrade.

The summary test seeds publications in several statuses with
citations, authors, and a proposal link, then reads the publications
block back from both metrics and health so the surfaces cannot
drift. The upgrade test builds a schema-18 database, migrates it,
and proves the DOI unique index and author-order uniqueness refuse
violations at the SQL layer, below every domain check.
"""

import sqlite3
from pathlib import Path

import pytest

from astrovault import publication_authors as authors
from astrovault import publication_citations as citations
from astrovault import publication_links as links
from astrovault.health import health
from astrovault.metrics import metrics
from astrovault.store import Store
from tests import conftest as cf
from tests.conftest import ACTOR
from tests.test_publications import advance, make_publication


def test_publications_metrics_and_health(network_store: Store) -> None:
    make_publication(network_store, doi="10.12345/example.1")
    advance(
        network_store,
        "pub-1",
        ("submitted", "2027-02-01"),
        ("accepted", "2027-05-01"),
        ("published", "2027-08-01"),
    )
    citations.record_citations(
        network_store,
        actor=ACTOR,
        code="pub-1",
        citation_count=25,
        source="ads",
        recorded_at="2027-09-01T00:00:00Z",
    )
    authors.add_author(network_store, actor=ACTOR, code="pub-1", investigator_code="pi-1")
    links.link_publication(
        network_store,
        actor=ACTOR,
        code="pub-1",
        kind="proposal",
        target_code="prop-1",
    )
    make_publication(network_store, "pub-2", kind="preprint")
    summary = metrics(network_store)["publications"]
    assert isinstance(summary, dict)
    assert summary["publications"] == 2
    assert summary["published_publications"] == 1
    assert summary["draft_publications"] == 1
    assert summary["citations_total"] == 25
    assert summary["impact_citations_total"] == 25
    assert summary["publication_authors"] == 1
    assert summary["citation_snapshots"] == 1
    assert summary["publication_proposal_links"] == 1
    by_status = metrics(network_store)["by_status"]
    assert isinstance(by_status, dict)
    assert by_status["publication"] == {"draft": 1, "published": 1}
    report = health(network_store)
    assert report["status"] == "ok" and report["schema_version"] == 19
    counts = report["counts"]
    assert isinstance(counts, dict)
    assert counts["publications"] == 2
    assert counts["publication_authors"] == 1
    assert counts["publication_proposals"] == 1
    assert report["publications"] == summary


def test_migration_19_upgrades_v018_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "v018.db"
    with cf.store_at_schema(path, monkeypatch, 18) as store:
        assert store.schema_version() == 18
        cf.make_site(store)
        cf.make_telescope(store)
    with cf.store_at_latest(path, monkeypatch) as store:
        assert store.schema_version() == 19
        assert {
            "publications",
            "citation_snapshots",
            "publication_authors",
            "publication_proposals",
            "publication_products",
            "publication_releases",
            "publication_grants",
        } <= cf.table_names(store)
        make_publication(store, doi="10.12345/example.1")
        # The partial unique index itself refuses a second claim.
        with pytest.raises(sqlite3.IntegrityError):
            store.conn.execute(
                "INSERT INTO publications(code, title, kind, doi, created_at, updated_at) "
                "VALUES ('pub-2', 'Copy', 'report', '10.12345/example.1', "
                "'2027-01-01T00:00:00Z', '2027-01-01T00:00:00Z')"
            )
        authors.add_author(store, actor=ACTOR, code="pub-1", external_name="Doe, Jane")
        with pytest.raises(sqlite3.IntegrityError):
            store.conn.execute(
                "INSERT INTO publication_authors(publication_code, external_name, "
                "author_order, created_at, updated_at) VALUES "
                "('pub-1', 'Smith, John', 1, '2027-01-01T00:00:00Z', "
                "'2027-01-01T00:00:00Z')"
            )
        # Stage-date ordering is a database invariant too.
        with pytest.raises(sqlite3.IntegrityError):
            store.conn.execute(
                "UPDATE publications SET accepted_on = '2027-06-01', "
                "published_on = '2027-05-01' WHERE code = 'pub-1'"
            )
