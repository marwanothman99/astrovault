"""Migration data, version 19: publications and impact tracking.

Publications are code-keyed with a declared kind and editorial
status; every stage carries its own date column so the lifecycle
history is stored fact. Partial unique indexes make DOI and arXiv
identifier uniqueness a database invariant when present (many
publications legitimately have neither). Citation snapshots and
authors are id-keyed children: a snapshot is one dated count from
one source, an author row is one ordered byline entry that is either
a registered investigator or an external name (a CHECK enforces
exactly one), with unique order per publication and a partial unique
index stopping one investigator appearing twice on one paper.

The four link tables are many-to-many joins to proposals, data
products, data releases, and grants, each pair unique by primary
key. Foreign keys point every child and link at its parents, and
CHECKs restate the vocabularies and bounds at the database layer:
kinds, statuses, citation sources, year and count ranges, author
order, and the stage-date ordering of the main editorial chain, so
no writer can store a paper published before it was accepted.
Append-only: released migrations are never edited. See ``schema.py``.
"""

from __future__ import annotations

from astrovault.schema_migrations_data import Migration

_TAIL = "notes TEXT NOT NULL DEFAULT '', created_at TEXT NOT NULL, updated_at TEXT NOT NULL"
_KINDS = (
    "'journal-article', 'conference-proceeding', 'preprint', " "'thesis', 'book-chapter', 'report'"
)
_STATUSES = "'draft', 'submitted', 'in-review', 'accepted', 'published', 'rejected', 'withdrawn'"
_SOURCES = "'ads', 'scopus', 'web-of-science', 'google-scholar', 'publisher', 'manual', 'other'"


def _link_table(name: str, target_column: str, target_table: str) -> tuple[str, str]:
    """One many-to-many link table plus its reverse index."""
    return (
        f"CREATE TABLE {name} ("
        "publication_code TEXT NOT NULL REFERENCES publications(code), "
        f"{target_column} TEXT NOT NULL REFERENCES {target_table}(code), "
        "added_by TEXT NOT NULL, added_at TEXT NOT NULL, "
        f"PRIMARY KEY (publication_code, {target_column}))",
        f"CREATE INDEX {name}_target_idx ON {name}({target_column}, publication_code)",
    )


PUBLICATION_MIGRATIONS: tuple[Migration, ...] = (
    (
        19,
        (
            "CREATE TABLE publications ("
            "code TEXT PRIMARY KEY, "
            "title TEXT NOT NULL, "
            "kind TEXT NOT NULL, "
            "status TEXT NOT NULL DEFAULT 'draft', "
            "journal TEXT NOT NULL DEFAULT '', "
            "year INTEGER, "
            "doi TEXT, "
            "arxiv_id TEXT, "
            "citation_count INTEGER NOT NULL DEFAULT 0, "
            "drafted_on TEXT, "
            "submitted_on TEXT, "
            "review_started_on TEXT, "
            "accepted_on TEXT, "
            "published_on TEXT, "
            "rejected_on TEXT, "
            "withdrawn_on TEXT, "
            "withdrawal_reason TEXT NOT NULL DEFAULT '', "
            f"{_TAIL}, "
            f"CHECK (kind IN ({_KINDS})), "
            f"CHECK (status IN ({_STATUSES})), "
            "CHECK (year IS NULL OR year BETWEEN 1900 AND 2100), "
            "CHECK (citation_count BETWEEN 0 AND 10000000), "
            "CHECK (drafted_on IS NULL OR submitted_on IS NULL "
            "OR submitted_on >= drafted_on), "
            "CHECK (submitted_on IS NULL OR review_started_on IS NULL "
            "OR review_started_on >= submitted_on), "
            "CHECK (submitted_on IS NULL OR accepted_on IS NULL "
            "OR accepted_on >= submitted_on), "
            "CHECK (review_started_on IS NULL OR accepted_on IS NULL "
            "OR accepted_on >= review_started_on), "
            "CHECK (accepted_on IS NULL OR published_on IS NULL "
            "OR published_on >= accepted_on), "
            "CHECK (submitted_on IS NULL OR rejected_on IS NULL "
            "OR rejected_on >= submitted_on))",
            "CREATE INDEX publications_status_idx " "ON publications(status, kind, year, code)",
            "CREATE INDEX publications_year_idx ON publications(year, code)",
            "CREATE UNIQUE INDEX publications_doi_unique_idx "
            "ON publications(doi) WHERE doi IS NOT NULL",
            "CREATE UNIQUE INDEX publications_arxiv_unique_idx "
            "ON publications(arxiv_id) WHERE arxiv_id IS NOT NULL",
            "CREATE TABLE citation_snapshots ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "publication_code TEXT NOT NULL REFERENCES publications(code), "
            "recorded_at TEXT NOT NULL, "
            "citation_count INTEGER NOT NULL, "
            "source TEXT NOT NULL, "
            "correction_reason TEXT NOT NULL DEFAULT '', "
            f"{_TAIL}, "
            "CHECK (citation_count BETWEEN 0 AND 10000000), "
            f"CHECK (source IN ({_SOURCES})))",
            "CREATE INDEX citation_snapshots_publication_idx "
            "ON citation_snapshots(publication_code, recorded_at, id)",
            "CREATE TABLE publication_authors ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "publication_code TEXT NOT NULL REFERENCES publications(code), "
            "investigator_code TEXT REFERENCES investigators(code), "
            "external_name TEXT NOT NULL DEFAULT '', "
            "author_order INTEGER NOT NULL, "
            "corresponding INTEGER NOT NULL DEFAULT 0, "
            "institution_code TEXT REFERENCES institutions(code), "
            f"{_TAIL}, "
            "UNIQUE (publication_code, author_order), "
            "CHECK (author_order BETWEEN 1 AND 10000), "
            "CHECK (corresponding IN (0, 1)), "
            "CHECK ((investigator_code IS NOT NULL) != (external_name != '')))",
            "CREATE UNIQUE INDEX publication_authors_investigator_idx "
            "ON publication_authors(publication_code, investigator_code) "
            "WHERE investigator_code IS NOT NULL",
            "CREATE INDEX publication_authors_publication_idx "
            "ON publication_authors(publication_code, author_order, id)",
            "CREATE INDEX publication_authors_institution_idx "
            "ON publication_authors(institution_code, publication_code)",
            *_link_table("publication_proposals", "proposal_code", "proposals"),
            *_link_table("publication_products", "product_code", "data_products"),
            *_link_table("publication_releases", "release_code", "data_releases"),
            *_link_table("publication_grants", "grant_code", "grants"),
        ),
    ),
)
