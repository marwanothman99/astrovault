"""Impact reports: where publications came from and how long they took.

Counts are distinct publications per group, never link rows: a paper
linked to two proposals in one cycle counts once for that cycle, and
its citations enter that cycle's total once. Cycle and institution
(the proposal PI's institution) come from linked proposals; telescope
comes through awarded allocations of linked proposals, because a
proposal that never received time on a telescope produced no
telescope impact. Only impact-bearing publications (accepted or
published, see ``vocab_publications``) enter the grouped counts;
drafts are pipeline and would inflate every figure they touched.

Time-to-publication measures whole calendar months (clamped
anniversaries, ``validation_dates.whole_calendar_months``) from the
earliest awarded allocation of a linked proposal — the allocation's
creation date is its award date — to the stored published date, with
the remainder days after the last whole month stated beside it.
Medians are exact doubled integers (``median_x2``) and shares are
floored basis points, so no float ever enters an impact figure.

The accepted-proposal fraction is reported two ways: with any linked
publication record, and with an impact-bearing one, because the gap
between them is precisely the accepted work still in the editorial
pipeline. The unpublished-allocations report lists awarded
allocations older than a declared whole-month horizon with no
impact-bearing publication, oldest first, and is a partial answer
(``ok`` false) while any stand.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation_numbers as vn
from astrovault import vocab_publications as vp
from astrovault.store import Row, Store
from astrovault.validation_dates import (
    add_calendar_months,
    parse_as_of_date,
    parse_date,
    whole_calendar_months,
)


def _median_x2(values: list[int]) -> int | None:
    """Exact doubled median of sorted-able ints; None when empty."""
    if not values:
        return None
    ordered = sorted(values)
    middle = len(ordered) // 2
    if len(ordered) % 2:
        return 2 * ordered[middle]
    return ordered[middle - 1] + ordered[middle]


def _grouped(store: Store, dimension: str) -> list[Row]:
    """Distinct impact publications/citations per cycle/institution/telescope.

    One literal query per dimension (closed mapping): the grouping
    join differs, everything else — distinct publications, published
    subset, citation total — is stated identically in each.
    """
    queries = {
        "cycle": """
            SELECT group_code, group_name, COUNT(*) AS publications,
              SUM(status = 'published') AS published,
              SUM(citation_count) AS citations
            FROM (SELECT DISTINCT p.cycle_code AS group_code,
                    c.name AS group_name, pub.code, pub.status,
                    pub.citation_count
                  FROM publication_proposals l
                  JOIN publications pub ON pub.code = l.publication_code
                    AND pub.status IN ('accepted', 'published')
                  JOIN proposals p ON p.code = l.proposal_code
                  JOIN observing_cycles c ON c.code = p.cycle_code)
            GROUP BY group_code, group_name ORDER BY group_code
            """,
        "institution": """
            SELECT group_code, group_name, COUNT(*) AS publications,
              SUM(status = 'published') AS published,
              SUM(citation_count) AS citations
            FROM (SELECT DISTINCT i.institution_code AS group_code,
                    inst.name AS group_name, pub.code, pub.status,
                    pub.citation_count
                  FROM publication_proposals l
                  JOIN publications pub ON pub.code = l.publication_code
                    AND pub.status IN ('accepted', 'published')
                  JOIN proposals p ON p.code = l.proposal_code
                  JOIN investigators i ON i.code = p.pi_code
                  JOIN institutions inst ON inst.code = i.institution_code)
            GROUP BY group_code, group_name ORDER BY group_code
            """,
        "telescope": """
            SELECT group_code, group_name, COUNT(*) AS publications,
              SUM(status = 'published') AS published,
              SUM(citation_count) AS citations
            FROM (SELECT DISTINCT a.telescope_code AS group_code,
                    t.name AS group_name, pub.code, pub.status,
                    pub.citation_count
                  FROM publication_proposals l
                  JOIN publications pub ON pub.code = l.publication_code
                    AND pub.status IN ('accepted', 'published')
                  JOIN allocations a ON a.proposal_code = l.proposal_code
                    AND a.status = 'awarded'
                  JOIN telescopes t ON t.code = a.telescope_code)
            GROUP BY group_code, group_name ORDER BY group_code
            """,
    }
    return store.query(queries[dimension])


def impact_report(store: Store) -> dict[str, object]:
    """Grouped impact counts, citation statistics, proposal fractions."""
    totals = store.query_one(
        "SELECT COUNT(*) AS publications, "
        "SUM(status = 'published') AS published, "
        "SUM(status = 'accepted') AS accepted, "
        "SUM(status IN ('accepted', 'published')) AS impact_bearing, "
        "COALESCE(SUM(citation_count), 0) AS citations_total, "
        "COALESCE(SUM(CASE WHEN status IN ('accepted', 'published') "
        "THEN citation_count END), 0) AS impact_citations "
        "FROM publications"
    )
    assert totals is not None  # noqa: S101 - aggregate always returns a row
    citations = [
        int(row["citation_count"])
        for row in store.query(
            "SELECT citation_count FROM publications " "WHERE status IN ('accepted', 'published')"
        )
    ]
    fractions = store.query_one(
        "SELECT COUNT(*) AS accepted_proposals, "
        "SUM(EXISTS (SELECT 1 FROM publication_proposals l "
        "WHERE l.proposal_code = p.code)) AS with_publication, "
        "SUM(EXISTS (SELECT 1 FROM publication_proposals l "
        "JOIN publications pub ON pub.code = l.publication_code "
        "WHERE l.proposal_code = p.code "
        "AND pub.status IN ('accepted', 'published'))) "
        "AS with_impact_publication "
        "FROM proposals p WHERE p.status = 'accepted'"
    )
    assert fractions is not None  # noqa: S101 - aggregate always returns a row
    accepted = int(fractions["accepted_proposals"])
    with_any = int(fractions["with_publication"] or 0)
    with_impact = int(fractions["with_impact_publication"] or 0)
    by_status = {
        str(row["status"]): int(row["n"])
        for row in store.query("SELECT status, COUNT(*) AS n FROM publications GROUP BY status")
    }
    by_kind = {
        str(row["kind"]): int(row["n"])
        for row in store.query("SELECT kind, COUNT(*) AS n FROM publications GROUP BY kind")
    }
    return {
        "publications": int(totals["publications"]),
        "published": int(totals["published"] or 0),
        "accepted": int(totals["accepted"] or 0),
        "impact_bearing": int(totals["impact_bearing"] or 0),
        "by_status": by_status,
        "by_kind": by_kind,
        "citations_total": int(totals["citations_total"]),
        "impact_citations_total": int(totals["impact_citations"]),
        "citations_median_x2": _median_x2(citations),
        "citations_max": max(citations) if citations else None,
        "per_cycle": _grouped(store, "cycle"),
        "per_institution": _grouped(store, "institution"),
        "per_telescope": _grouped(store, "telescope"),
        "accepted_proposals": accepted,
        "accepted_proposals_with_publication": with_any,
        "accepted_proposals_with_publication_bps": vn.share_bps(with_any, accepted),
        "accepted_proposals_with_impact_publication": with_impact,
        "accepted_proposals_with_impact_publication_bps": vn.share_bps(with_impact, accepted),
    }


def _time_records(store: Store) -> list[Row]:
    """One row per published paper with an awarded linked allocation."""
    rows = store.query(
        "SELECT pub.code, pub.title, pub.published_on, pub.citation_count, "
        "MIN(date(a.created_at)) AS awarded_on, "
        "COUNT(DISTINCT l.proposal_code) AS linked_proposals "
        "FROM publications pub "
        "JOIN publication_proposals l ON l.publication_code = pub.code "
        "JOIN allocations a ON a.proposal_code = l.proposal_code "
        "AND a.status = 'awarded' "
        "WHERE pub.status = 'published' AND pub.published_on IS NOT NULL "
        "GROUP BY pub.code, pub.title, pub.published_on, pub.citation_count "
        "ORDER BY pub.code"
    )
    records: list[Row] = []
    for row in rows:
        awarded = parse_date(str(row["awarded_on"]), "awarded_on")
        published = parse_date(str(row["published_on"]), "published_on")
        months = whole_calendar_months(awarded, published)
        records.append(
            {
                **row,
                "months_to_publication": months,
                "remainder_days": (published - add_calendar_months(awarded, months)).days,
                "days_to_publication": (published - awarded).days,
            }
        )
    records.sort(key=lambda r: (int(r["months_to_publication"]), str(r["code"])))
    return records


def time_to_publication(store: Store, limit: int = 100, offset: int = 0) -> dict[str, object]:
    """Months from earliest award to publication, per paper plus median."""
    limit, offset = rc.page_bounds(limit, offset)
    records = _time_records(store)
    months = [int(record["months_to_publication"]) for record in records]
    return {
        "publications_measured": len(records),
        "median_months_x2": _median_x2(months),
        "min_months": min(months) if months else None,
        "max_months": max(months) if months else None,
        "records": records[offset : offset + limit],
        "total": len(records),
    }


def unpublished_allocations(
    store: Store,
    older_than_months: int = vp.DEFAULT_UNPUBLISHED_MONTHS,
    as_of: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, object]:
    """Awarded allocations past the horizon with no impact publication.

    Age is whole calendar months from the award date to ``as_of``;
    an allocation is listed when its age exceeds the horizon, so at
    exactly the horizon it is not yet overdue. ``ok`` is false while
    any stand (the CLI exits 1).
    """
    horizon = vn.require_int(
        older_than_months, "older_than_months", minimum=0, maximum=vp.MAX_UNPUBLISHED_MONTHS
    )
    limit, offset = rc.page_bounds(limit, offset)
    moment = parse_as_of_date(as_of)
    rows = store.query(
        "SELECT a.id AS allocation_id, a.proposal_code, a.telescope_code, "
        "a.allocated_minutes, date(a.created_at) AS awarded_on, "
        "p.cycle_code, p.title AS proposal_title, "
        "(SELECT COUNT(*) FROM publication_proposals l "
        "WHERE l.proposal_code = a.proposal_code) AS linked_publications "
        "FROM allocations a JOIN proposals p ON p.code = a.proposal_code "
        "WHERE a.status = 'awarded' AND NOT EXISTS ("
        "SELECT 1 FROM publication_proposals l "
        "JOIN publications pub ON pub.code = l.publication_code "
        "WHERE l.proposal_code = a.proposal_code "
        "AND pub.status IN ('accepted', 'published')) "
        "ORDER BY a.created_at, a.id"
    )
    overdue: list[Row] = []
    for row in rows:
        awarded = parse_date(str(row["awarded_on"]), "awarded_on")
        age = whole_calendar_months(awarded, moment)
        if age > horizon:
            overdue.append({**row, "age_months": age})
    overdue.sort(key=lambda r: (-int(r["age_months"]), int(r["allocation_id"])))
    return {
        "as_of": moment.isoformat(),
        "older_than_months": horizon,
        "unpublished_allocations": len(overdue),
        "records": overdue[offset : offset + limit],
        "total": len(overdue),
        "ok": not overdue,
    }
