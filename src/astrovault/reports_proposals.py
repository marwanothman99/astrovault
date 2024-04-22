"""Proposals report: decision flow, demand vs award, and review scores.

The population is proposals matching the cycle filter whose submission
moment is in the date range; a never-submitted draft is attributed to
its creation moment, so drafts are counted rather than silently dropped
when a range is given. Requested minutes are reported for the whole
population and for ever-submitted proposals separately; allocated
minutes are currently ``awarded`` allocations of those proposals
(declined/expired awards hold no time). Oversubscription is
ever-submitted requested over allocated, so it can exceed 10000 bps;
acceptance is accepted over decided (accepted + rejected). Review
scores are the reviews of the population proposals: count, min, max,
and mean in exact tenths (``None`` when there are no reviews).
"""

from __future__ import annotations

from typing import Any

from astrovault import reports_common as rp
from astrovault.store import Row, Store

_FIELDS = (
    "total_proposals",
    "draft_proposals",
    "ever_submitted",
    "submitted_proposals",
    "under_review_proposals",
    "accepted_proposals",
    "rejected_proposals",
    "withdrawn_proposals",
    "requested_minutes",
    "requested_submitted_minutes",
    "allocated_minutes",
    "review_count",
    "review_score_total",
)

_POPULATION = (
    "WITH population AS ("
    "SELECT p.*, COALESCE(alloc.allocated_minutes, 0) AS allocated_minutes "
    "FROM proposals p LEFT JOIN ("
    "SELECT proposal_code, SUM(allocated_minutes) AS allocated_minutes "
    "FROM allocations WHERE status = 'awarded' GROUP BY proposal_code"
    ") alloc ON alloc.proposal_code = p.code "
    "WHERE (:cycle IS NULL OR p.cycle_code = :cycle) AND "
    + rp.ts_in_range("COALESCE(p.submitted_at, p.created_at)")
    + ") "
)

_AGGREGATES = (
    "COUNT(*) AS total_proposals, "
    "COALESCE(SUM(p.status = 'draft'), 0) AS draft_proposals, "
    "COALESCE(SUM(p.status != 'draft'), 0) AS ever_submitted, "
    "COALESCE(SUM(p.status = 'submitted'), 0) AS submitted_proposals, "
    "COALESCE(SUM(p.status = 'under_review'), 0) AS under_review_proposals, "
    "COALESCE(SUM(p.status = 'accepted'), 0) AS accepted_proposals, "
    "COALESCE(SUM(p.status = 'rejected'), 0) AS rejected_proposals, "
    "COALESCE(SUM(p.status = 'withdrawn'), 0) AS withdrawn_proposals, "
    "COALESCE(SUM(p.requested_minutes), 0) AS requested_minutes, "
    "COALESCE(SUM(CASE WHEN p.status != 'draft' THEN p.requested_minutes "
    "ELSE 0 END), 0) AS requested_submitted_minutes, "
    "COALESCE(SUM(p.allocated_minutes), 0) AS allocated_minutes"
)

# Dimension sections: key name -> (select expression, join, group expression).
_DIMENSIONS: dict[str, tuple[str, str, str]] = {
    "by_cycle": ("cycle_code", "", "p.cycle_code"),
    "by_science_category": ("science_category", "", "p.science_category"),
    "by_institution": (
        "institution_code",
        "JOIN investigators pi ON pi.code = p.pi_code ",
        "pi.institution_code",
    ),
}


def _decorate(row: Row, key: str | None) -> dict[str, Any]:
    record: dict[str, Any] = {key: row[key]} if key else {}
    record.update(rp.int_fields(row, _FIELDS))
    decided = record["accepted_proposals"] + record["rejected_proposals"]
    record["acceptance_rate_bps"] = rp.basis_points(record["accepted_proposals"], decided)
    record["oversubscription_bps"] = rp.basis_points(
        record["requested_submitted_minutes"], record["allocated_minutes"]
    )
    for bound in ("review_score_min", "review_score_max"):
        value = row.get(bound)
        record[bound] = int(value) if value is not None else None
    record["review_score_mean_tenths"] = rp.mean_tenths(
        record["review_score_total"], record["review_count"]
    )
    return record


def _review_join(group: str | None) -> str:
    """Per-group review aggregates joined onto the population aggregate."""
    if group is None:
        return (
            "LEFT JOIN (SELECT COUNT(*) AS review_count, "
            "COALESCE(SUM(r.score), 0) AS review_score_total, "
            "MIN(r.score) AS review_score_min, MAX(r.score) AS review_score_max "
            "FROM reviews r JOIN population p2 ON p2.code = r.proposal_code) rev ON 1 = 1"
        )
    join = "JOIN investigators pi ON pi.code = p2.pi_code " if "pi." in group else ""
    group2 = group.replace("p.", "p2.")
    return (
        "LEFT JOIN (SELECT "  # noqa: S608 - static dimension expressions only
        f"{group2} AS group_key, COUNT(*) AS review_count, "
        "COALESCE(SUM(r.score), 0) AS review_score_total, "
        "MIN(r.score) AS review_score_min, MAX(r.score) AS review_score_max "
        f"FROM reviews r JOIN population p2 ON p2.code = r.proposal_code {join}"
        f"GROUP BY {group2}) rev ON rev.group_key = {group}"
    )


def _query(
    store: Store, params: dict[str, object], dimension: str | None, limit: int, offset: int
) -> tuple[list[dict[str, Any]], int]:
    if dimension is None:
        sql = (
            _POPULATION + f"SELECT {_AGGREGATES}, rev.review_count, rev.review_score_total, "  # noqa: S608
            "rev.review_score_min, rev.review_score_max "
            f"FROM population p {_review_join(None)}"
        )
        row = store.query_one(sql, params)
        return [_decorate(row or {}, None)], 1
    key, join, group = _DIMENSIONS[dimension]
    sql = (
        _POPULATION + f"SELECT {group} AS {key}, {_AGGREGATES}, "  # noqa: S608
        "COALESCE(rev.review_count, 0) AS review_count, "
        "COALESCE(rev.review_score_total, 0) AS review_score_total, "
        "rev.review_score_min, rev.review_score_max "
        f"FROM population p {join}{_review_join(group)} GROUP BY {group}"
    )
    rows, total = rp.paged_section(store, sql, params, order_by=key, limit=limit, offset=offset)
    return [_decorate(row, key) for row in rows], total


def proposals_report(
    store: Store,
    *,
    cycle_code: str | None = None,
    window: rp.ReportWindow | None = None,
) -> dict[str, object]:
    """Decision counts, demand vs award, and review scores (module doc)."""
    cycle = rp.known_code(store, "observing_cycles", "cycle", cycle_code, "cycle_code")
    window = window or rp.ReportWindow()
    span = window.span()
    limit, offset = window.limit, window.offset
    params: dict[str, object] = {"cycle": cycle, **span.params()}
    totals = _query(store, params, None, limit, offset)[0][0]
    sections: dict[str, Row] = {}
    for dimension in _DIMENSIONS:
        records, total = _query(store, params, dimension, limit, offset)
        sections[dimension] = rp.section(records, total, limit, offset)
    recommendations, rec_total = rp.paged_section(
        store,
        _POPULATION + "SELECT r.recommendation AS recommendation, COUNT(*) AS reviews "
        "FROM reviews r JOIN population p ON p.code = r.proposal_code "
        "GROUP BY r.recommendation",
        params,
        order_by="recommendation",
        limit=limit,
        offset=offset,
    )
    sections["reviews_by_recommendation"] = rp.section(
        [dict(row) for row in recommendations], rec_total, limit, offset
    )
    filters: dict[str, object] = {"cycle_code": cycle, **span.filters()}
    return rp.envelope("proposals", filters, totals, sections)
