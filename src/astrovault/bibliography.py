"""Bibliography export and import over the BibTeX subset.

Export renders accepted and published publications only — the
bibliography of record, not the editorial pipeline — sorted by
first author, then year, then title, with the publication code as
citation key. Kinds map to entry types (journal-article to
``article``, conference-proceeding to ``inproceedings``, preprint
to ``misc``, thesis to ``phdthesis``, book-chapter to
``incollection``, report to ``techreport``) and the venue text to
that type's venue field (``journal``/``booktitle``/``howpublished``/
``school``/``institution``); arXiv identifiers export as ``eprint``
with ``archivePrefix = {arXiv}``.

Import is the shared bulk contract: one transaction, a savepoint
per entry, whole-file rollback by default, ``skip_invalid`` commits
the valid entries, ``dry_run`` validates only, and the report lists
entry errors with their entry numbers while the CLI exits 1 on any
failure. The citation key, lowercased, becomes the publication
code, so keys must already be code-shaped; duplicate keys, existing
codes, and duplicate DOIs (in the file or the database) are entry
errors, never silent overwrites. Imported authors are external
names in byline order. Status defaults to published (a bibliography
file describes work that exists); stage dates come from explicit
``submitted``/``accepted``/``published`` date fields when present,
else a published entry with year and month stamps the first of
that month, and a year alone leaves the date unstated rather than
inventing one.
"""

from __future__ import annotations

from astrovault import bibtex, latex_text, publication_authors, publications
from astrovault import registry_common as rc
from astrovault import validation_text as vt
from astrovault import vocab_publications as vp
from astrovault.csv_input import read_input_text
from astrovault.errors import AstrovaultError, refuse
from astrovault.store import Store
from astrovault.validation_dates import optional_date

_KIND_TO_ENTRY = {
    "journal-article": ("article", "journal"),
    "conference-proceeding": ("inproceedings", "booktitle"),
    "preprint": ("misc", "howpublished"),
    "thesis": ("phdthesis", "school"),
    "book-chapter": ("incollection", "booktitle"),
    "report": ("techreport", "institution"),
}
_ENTRY_TO_KIND = {
    "article": "journal-article",
    "inproceedings": "conference-proceeding",
    "conference": "conference-proceeding",
    "misc": "preprint",
    "unpublished": "preprint",
    "phdthesis": "thesis",
    "mastersthesis": "thesis",
    "thesis": "thesis",
    "incollection": "book-chapter",
    "inbook": "book-chapter",
    "techreport": "report",
    "report": "report",
}
_VENUE_FIELDS = ("journal", "booktitle", "school", "institution", "howpublished", "publisher")


def export_bibliography(
    store: Store,
    *,
    kind: str | None = None,
    year: int | None = None,
    status: str | None = None,
) -> str:
    """BibTeX text for accepted/published publications, sorted stably."""
    kind = vt.optional_choice(kind, vp.PUBLICATION_KINDS, "kind")
    status = vt.optional_choice(status, vp.IMPACT_STATUSES, "status")
    rows = store.query(
        "SELECT * FROM publications WHERE status IN ('accepted', 'published') "
        "AND (:kind IS NULL OR kind = :kind) AND (:year IS NULL OR year = :year) "
        "AND (:status IS NULL OR status = :status)",
        {"kind": kind, "year": year, "status": status},
    )
    author_rows = store.query(
        "SELECT a.publication_code, COALESCE(i.full_name, a.external_name) AS name "
        "FROM publication_authors a "
        "LEFT JOIN investigators i ON i.code = a.investigator_code "
        "ORDER BY a.publication_code, a.author_order, a.id"
    )
    authors: dict[str, list[str]] = {}
    for row in author_rows:
        authors.setdefault(str(row["publication_code"]), []).append(str(row["name"]))
    rows.sort(
        key=lambda r: (
            (authors.get(str(r["code"]), [""])[0]).casefold(),
            int(r["year"]) if r["year"] is not None else 9999,
            str(r["title"]).casefold(),
            str(r["code"]),
        )
    )
    chunks: list[str] = []
    for row in rows:
        entry_type, venue_field = _KIND_TO_ENTRY[str(row["kind"])]
        fields: list[tuple[str, str]] = []
        names = authors.get(str(row["code"]), [])
        if names:
            fields.append(("author", " and ".join(names)))
        fields.append(("title", str(row["title"])))
        if row["journal"]:
            fields.append((venue_field, str(row["journal"])))
        if row["year"] is not None:
            fields.append(("year", str(row["year"])))
        if row["doi"]:
            fields.append(("doi", str(row["doi"])))
        if row["arxiv_id"]:
            fields.append(("eprint", str(row["arxiv_id"])))
            fields.append(("archivePrefix", "arXiv"))
        chunks.append(latex_text.render_entry(entry_type, str(row["code"]), fields))
    return "\n".join(chunks)


class _Rollback(Exception):
    """Internal: unwind the import transaction carrying the report."""

    def __init__(self, report: dict[str, object]) -> None:
        self.report = report


def _entry_year(entry: bibtex.BibEntry) -> int | None:
    raw = entry.fields.get("year", "")
    if not raw:
        return None
    if not raw.isdigit():
        raise refuse("invalid_year", f"entry {entry.key}: year is not a year: {raw!r}")
    return int(raw)


def _entry_arxiv(entry: bibtex.BibEntry) -> str | None:
    if entry.fields.get("arxivid"):
        return entry.fields["arxivid"]
    prefix = entry.fields.get("archiveprefix", "")
    if entry.fields.get("eprint") and prefix.lower() in ("", "arxiv"):
        return entry.fields["eprint"]
    return None


def _apply_entry(store: Store, actor: str, entry: bibtex.BibEntry, status: str) -> str:
    kind = _ENTRY_TO_KIND.get(entry.entry_type)
    if kind is None:
        raise refuse(
            "bibtex_entry_type_unsupported",
            f"entry {entry.key}: @{entry.entry_type} has no publication kind",
        )
    code = vt.require_code(entry.key.lower(), "key")
    title = entry.fields.get("title", "")
    if not title:
        raise refuse("bibtex_title_missing", f"entry {entry.key}: title is required")
    venue = next((entry.fields[name] for name in _VENUE_FIELDS if entry.fields.get(name)), "")
    year = _entry_year(entry)
    stage_dates = {
        stage: optional_date(entry.fields.get(stage), stage)
        for stage in ("submitted", "accepted", "published")
    }
    month_raw = entry.fields.get("month", "")
    if status == "published" and stage_dates["published"] is None and year and month_raw:
        if not month_raw.isdigit() or not 1 <= int(month_raw) <= 12:
            raise refuse("invalid_month", f"entry {entry.key}: month is not 1-12: {month_raw!r}")
        stage_dates["published"] = f"{year:04d}-{int(month_raw):02d}-01"
    ordered = [value for value in stage_dates.values() if value is not None]
    if ordered != sorted(ordered):
        raise refuse(
            "stage_date_out_of_order",
            f"entry {entry.key}: stage dates are out of order: {stage_dates}",
        )
    drafted = ordered[0] if ordered else None
    publications.create_publication(
        store,
        actor=actor,
        code=code,
        title=title,
        kind=kind,
        journal=venue,
        year=year,
        doi=entry.fields.get("doi"),
        arxiv_id=_entry_arxiv(entry),
        drafted_on=drafted,
        notes=entry.fields.get("note", ""),
    )
    values: dict[str, object] = {"status": status}
    for stage, column in (
        ("submitted", "submitted_on"),
        ("accepted", "accepted_on"),
        ("published", "published_on"),
    ):
        if stage_dates[stage] is not None:
            values[column] = stage_dates[stage]
    rc.update_row(store, "publications", code, values)
    for name in entry.authors:
        publication_authors.add_author(store, actor=actor, code=code, external_name=name)
    return code


def import_bibliography(
    store: Store,
    *,
    actor: str,
    path: str,
    status: str = "published",
    skip_invalid: bool = False,
    dry_run: bool = False,
) -> dict[str, object]:
    """Import a BibTeX file under the shared bulk-ingest contract."""
    actor = vt.require_actor(actor)
    status = vt.require_choice(status, vp.PUBLICATION_STATUSES, "status")
    text = read_input_text(path, "bibliography")
    entries, failures = bibtex.parse_bibtex(text)
    parse_failures = len(failures)
    seen_keys: set[str] = set()
    seen_dois: set[str] = set()
    created: list[str] = []
    try:
        with store.transaction():
            for entry in entries:
                try:
                    key = entry.key.lower()
                    if key in seen_keys:
                        raise refuse(
                            "bibtex_key_duplicate",
                            f"entry {entry.key}: duplicate citation key in file",
                        )
                    seen_keys.add(key)
                    doi = entry.fields.get("doi", "")
                    if doi and doi in seen_dois:
                        raise refuse(
                            "doi_taken",
                            f"entry {entry.key}: duplicate DOI in file: {doi}",
                        )
                    if doi:
                        seen_dois.add(doi)
                    with store.savepoint():
                        created.append(_apply_entry(store, actor, entry, status))
                except AstrovaultError as error:
                    failures.append(
                        {
                            "entry": entry.index,
                            "key": entry.key,
                            "line": entry.line,
                            "error": error.code,
                            "message": error.message,
                        }
                    )
            failures.sort(key=lambda failure: int(str(failure["entry"])))
            rolled_back = dry_run or (bool(failures) and not skip_invalid)
            report: dict[str, object] = {
                "source": path,
                "format": "bibtex",
                "status": status,
                "dry_run": dry_run,
                "skip_invalid": skip_invalid,
                "total": len(entries) + parse_failures,
                "applied": 0 if rolled_back else len(created),
                "would_apply": len(created),
                "failed": len(failures),
                "created": [] if rolled_back else created,
                "failures": failures,
            }
            if rolled_back:
                raise _Rollback(report)
            store.audit(
                actor,
                "bibliography.import",
                "bibliography_import",
                path,
                applied=len(created),
                failed=len(failures),
            )
            return report
    except _Rollback as rollback:
        return rollback.report
