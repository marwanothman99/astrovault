"""Publications: registry, editorial lifecycle, citation snapshots.

A publication starts as a draft stamped with its drafted date and
walks the declared lifecycle (``vocab_publications``); every
transition records the stage date it entered, and a stage date may
not precede the stages before it, so the stored history is always a
possible editorial timeline. Resubmission after rejection and return
to draft reset the later stage dates, because the new round's dates
replace the old round's rather than interleaving with them; the
audit trail keeps the full history either way. Publishing fills a
missing year from the publication date (an explicitly recorded year
wins: online-first and issue years legitimately differ).

DOI and arXiv identifiers are unique when present: creation and
update name the current holder on conflict, and partial unique
indexes back the rule at the database layer. Citation counts move
only through snapshots (see ``vocab_publications``): each snapshot
names its source and instant, snapshots are time-ordered, and a
falling count requires a correction reason. Authorship, links, and
impact reports live in their sibling modules.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from astrovault import registry_common as rc
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_publications as vp
from astrovault.errors import conflict, refuse, state
from astrovault.registry_shapes import inserter, lister
from astrovault.store import Row, Store
from astrovault.validation_dates import (
    format_datetime,
    optional_date,
    parse_date,
    parse_datetime,
    utc_now,
)

_insert = inserter("publications", "publication")


def enrich_publication(row: Row) -> Row:
    """Attach derived flags a reader should not recompute."""
    row["impact_bearing"] = row["status"] in vp.IMPACT_STATUSES
    row["stage_dates"] = {
        status: row[column] for status, column in vp.PUBLICATION_STAGE_COLUMNS.items()
    }
    return row


def _check_identifier_free(
    store: Store, column: str, value: str | None, code: str, label: str
) -> None:
    """Refuse an identifier another publication already claims."""
    if value is None:
        return
    holder = store.query_one(
        f"SELECT code FROM publications WHERE {column} = ? AND code != ?",  # noqa: S608
        (value, code),
    )
    if holder is not None:
        raise conflict(
            f"{label}_taken",
            f"{label} {value} already belongs to publication {holder['code']}",
        )


def _validated_year(year: int | None) -> int | None:
    return vn.optional_int(
        year, "year", minimum=vp.MIN_PUBLICATION_YEAR, maximum=vp.MAX_PUBLICATION_YEAR
    )


def create_publication(
    store: Store,
    *,
    actor: str,
    code: str,
    title: str,
    kind: str,
    journal: str = "",
    year: int | None = None,
    doi: str | None = None,
    arxiv_id: str | None = None,
    drafted_on: str | None = None,
    notes: str = "",
) -> Row:
    actor, code = vt.require_actor_code(actor, code)
    values = rc.coded_values(
        code,
        status="draft",
        title=vt.require_text(title, "title", max_length=1000),
        kind=vt.require_choice(kind, vp.PUBLICATION_KINDS, "kind"),
        journal=vt.optional_text(journal, "journal", max_length=500),
        year=_validated_year(year),
        doi=vt.optional_doi(doi),
        arxiv_id=vt.optional_arxiv_id(arxiv_id),
        citation_count=0,
        drafted_on=optional_date(drafted_on, "drafted_on") or utc_now().date().isoformat(),
        notes=vt.optional_text(notes, "notes"),
    )
    with store.transaction():
        _check_identifier_free(store, "doi", values["doi"], code, "doi")  # type: ignore[arg-type]
        _check_identifier_free(store, "arxiv_id", values["arxiv_id"], code, "arxiv_id")  # type: ignore[arg-type]
        try:
            return enrich_publication(
                _insert(store, values, actor, kind=values["kind"], doi=values["doi"])
            )
        except sqlite3.IntegrityError as exc:
            raise conflict(
                "identifier_taken", f"publication identifier already claimed: {exc}"
            ) from exc


def get_publication(store: Store, code: str) -> Row:
    """One publication with author, citation, and link counts."""
    row = enrich_publication(store.fetch("publications", vt.require_code(code), "publication"))
    counts = store.query_one(
        "SELECT (SELECT COUNT(*) FROM publication_authors "
        "WHERE publication_code = :code) AS author_count, "
        "(SELECT COUNT(*) FROM publication_authors WHERE publication_code = :code "
        "AND corresponding = 1) AS corresponding_count, "
        "(SELECT COUNT(*) FROM citation_snapshots "
        "WHERE publication_code = :code) AS citation_snapshots, "
        "(SELECT COUNT(*) FROM publication_proposals "
        "WHERE publication_code = :code) AS linked_proposals, "
        "(SELECT COUNT(*) FROM publication_products "
        "WHERE publication_code = :code) AS linked_products, "
        "(SELECT COUNT(*) FROM publication_releases "
        "WHERE publication_code = :code) AS linked_releases, "
        "(SELECT COUNT(*) FROM publication_grants "
        "WHERE publication_code = :code) AS linked_grants",
        {"code": row["code"]},
    )
    assert counts is not None  # noqa: S101 - aggregate always returns a row
    row.update(counts)
    return row


list_publications = lister(
    "publications",
    vp.PUBLICATION_STATUSES,
    ("code", "title", "journal", "doi", "arxiv_id", "kind"),
    filters=(("kind", vp.PUBLICATION_KINDS), ("year", "int")),
    enrich=enrich_publication,
)


def update_publication(
    store: Store,
    *,
    actor: str,
    code: str,
    title: str | None = None,
    kind: str | None = None,
    journal: str | None = None,
    year: int | None = None,
    clear_year: bool = False,
    doi: str | None = None,
    arxiv_id: str | None = None,
    notes: str | None = None,
) -> Row:
    """Correct bibliographic metadata; empty doi/arxiv/journal clears.

    ``None`` means unchanged for every field. Clearing the year needs
    the explicit ``clear_year`` flag because ``year=None`` already
    means unchanged; giving both is ambiguous and refused.
    """
    actor, code = vt.require_actor_code(actor, code)
    if clear_year and year is not None:
        raise refuse("ambiguous_quantity", "give only one of year or clear_year")
    changes: dict[str, object] = {}
    if title is not None:
        changes["title"] = vt.require_text(title, "title", max_length=1000)
    if kind is not None:
        changes["kind"] = vt.require_choice(kind, vp.PUBLICATION_KINDS, "kind")
    if journal is not None:
        changes["journal"] = vt.optional_text(journal, "journal", max_length=500)
    if clear_year:
        changes["year"] = None
    elif year is not None:
        changes["year"] = _validated_year(year)
    if doi is not None:
        changes["doi"] = vt.optional_doi(doi)
    if arxiv_id is not None:
        changes["arxiv_id"] = vt.optional_arxiv_id(arxiv_id)
    if notes is not None:
        changes["notes"] = vt.optional_text(notes, "notes")
    if not changes:
        raise refuse("no_changes", "nothing to update")
    with store.transaction():
        store.fetch("publications", code, "publication")
        if "doi" in changes:
            _check_identifier_free(store, "doi", changes["doi"], code, "doi")  # type: ignore[arg-type]
        if "arxiv_id" in changes:
            _check_identifier_free(store, "arxiv_id", changes["arxiv_id"], code, "arxiv_id")  # type: ignore[arg-type]
        try:
            row = rc.apply_update(
                store,
                actor,
                code,
                changes,
                "publication.update",
                {"fields": sorted(changes)},
                table="publications",
                label="publication",
            )
        except sqlite3.IntegrityError as exc:
            raise conflict(
                "identifier_taken", f"publication identifier already claimed: {exc}"
            ) from exc
        return enrich_publication(row)


# Stage dates that must not follow the date being entered, per target
# status: the editorial chain each stage concludes.
_PRIOR_STAGES: dict[str, tuple[str, ...]] = {
    "submitted": ("drafted_on",),
    "in-review": ("drafted_on", "submitted_on"),
    "accepted": ("drafted_on", "submitted_on", "review_started_on"),
    "published": ("submitted_on", "review_started_on", "accepted_on"),
    "rejected": ("submitted_on", "review_started_on"),
    "withdrawn": (
        "drafted_on",
        "submitted_on",
        "review_started_on",
        "accepted_on",
        "published_on",
        "rejected_on",
    ),
    "draft": ("rejected_on", "withdrawn_on"),
}


def set_publication_status(
    store: Store,
    *,
    actor: str,
    code: str,
    status: str,
    on_date: str | None = None,
    reason: str = "",
) -> Row:
    """Move a publication through its lifecycle, stamping the stage date.

    ``on_date`` defaults to today (UTC). Withdrawal records its reason
    when given; returning to draft or resubmitting clears the later
    stage dates of the round that ended.
    """
    actor, code = vt.require_actor_code(actor, code)
    status = vt.require_choice(status, vp.PUBLICATION_STATUSES, "status")
    entered = parse_date(on_date, "on_date") if on_date else utc_now().date()
    reason = vt.optional_text(reason, "reason", max_length=1000)
    with store.transaction():
        row = store.fetch("publications", code, "publication")
        rc.check_transition(str(row["status"]), status, vp.PUBLICATION_TRANSITIONS, "publication")
        prior_stages = _PRIOR_STAGES[status]
        if status == "submitted" and row["status"] == "rejected":
            prior_stages = (*prior_stages, "rejected_on")
        for column in prior_stages:
            prior = row[column]
            if prior is not None and entered < parse_date(str(prior), column):
                raise state(
                    "stage_date_out_of_order",
                    f"{status} date {entered.isoformat()} is before "
                    f"{column} {prior} for publication {code}",
                )
        values: dict[str, object] = {
            "status": status,
            vp.PUBLICATION_STAGE_COLUMNS[status]: entered.isoformat(),
        }
        if status == "draft":
            values.update(
                submitted_on=None,
                review_started_on=None,
                accepted_on=None,
                published_on=None,
                rejected_on=None,
                withdrawn_on=None,
                withdrawal_reason="",
            )
        elif status == "submitted" and row["status"] == "rejected":
            values.update(review_started_on=None, accepted_on=None, rejected_on=None)
        elif status == "withdrawn":
            values["withdrawal_reason"] = reason
        elif status == "published" and row["year"] is None:
            values["year"] = entered.year
        updated = rc.apply_update(
            store,
            actor,
            code,
            values,
            "publication.status",
            {"from": row["status"], "to": status, "on": entered.isoformat()},
            table="publications",
            label="publication",
        )
        return enrich_publication(updated)


def record_citations(
    store: Store,
    *,
    actor: str,
    code: str,
    citation_count: int,
    source: str,
    recorded_at: str | None = None,
    correction_reason: str = "",
    notes: str = "",
) -> Row:
    """Record one citation snapshot and move the stored count to it.

    Snapshots are time-ordered per publication. A count below the
    current one is a correction and must carry its reason; an equal
    or rising count needs none.
    """
    actor, code = vt.require_actor_code(actor, code)
    count = vn.require_int(
        citation_count, "citation_count", minimum=0, maximum=vp.MAX_CITATION_COUNT
    )
    source = vt.require_choice(source, vp.CITATION_SOURCES, "source")
    moment = parse_datetime(recorded_at, "recorded_at") if recorded_at else utc_now()
    correction = vt.optional_text(correction_reason, "correction_reason", max_length=1000)
    notes = vt.optional_text(notes, "notes")
    with store.transaction():
        row = store.fetch("publications", code, "publication")
        latest = store.query_one(
            "SELECT recorded_at FROM citation_snapshots WHERE publication_code = ? "
            "ORDER BY recorded_at DESC, id DESC LIMIT 1",
            (code,),
        )
        if latest is not None and format_datetime(moment) < str(latest["recorded_at"]):
            raise state(
                "snapshot_out_of_order",
                f"citation snapshot at {format_datetime(moment)} is before the "
                f"latest snapshot at {latest['recorded_at']} for publication {code}",
            )
        current = int(row["citation_count"])
        if count < current and not correction:
            raise state(
                "citation_decrease_needs_correction",
                f"citation count for {code} would fall from {current} to {count}; "
                "give a correction reason",
            )
        snapshot = rc.insert_audited_row(
            store,
            "citation_snapshots",
            {
                "publication_code": code,
                "recorded_at": format_datetime(moment),
                "citation_count": count,
                "source": source,
                "correction_reason": correction,
                "notes": notes,
            },
            actor,
            "citation_snapshot.record",
            publication_code=code,
            citation_count=count,
            source=source,
        )
        rc.update_row(store, "publications", code, {"citation_count": count})
        snapshot["previous_citation_count"] = current
        snapshot["delta"] = count - current
        return snapshot


def list_citation_snapshots(
    store: Store, code: str, limit: int = 100, offset: int = 0
) -> tuple[list[Row], int]:
    """One publication's snapshots, newest first; publication verified."""
    code = vt.require_code(code)
    store.fetch("publications", code, "publication")
    return rc.paged_table(
        store,
        "citation_snapshots",
        where="WHERE publication_code = :code",
        params={"code": code},
        order_by="recorded_at DESC, id DESC",
        page=(limit, offset),
    )


def stage_date(row: Row, status: str) -> date | None:
    """The stored date a publication entered ``status``, if recorded."""
    value = row[vp.PUBLICATION_STAGE_COLUMNS[status]]
    return parse_date(str(value), status) if value is not None else None
