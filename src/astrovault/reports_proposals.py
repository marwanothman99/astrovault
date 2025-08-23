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

Totals, the three grouped sections, and reviews-by-recommendation
come from one literal dimension-union statement: each proposal and
each review contributes one row per dimension, and single aggregates
group them. No SQL is assembled from fragments.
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

_DIMENSIONS = (
    ("by_cycle", "cycle_code"),
    ("by_science_category", "science_category"),
    ("by_institution", "institution_code"),
)


def _decorate(row: Row, key: str | None) -> dict[str, Any]:
    record: dict[str, Any] = {key: row["dimension_key"]} if key else {}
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


def _dimension_rows(store: Store, params: dict[str, object]) -> list[Row]:
    """Every totals/section aggregate in one dimension-union query."""
    return store.query(
        """
        WITH population AS (
          SELECT p.code AS code, p.cycle_code AS cycle_code,
                 p.science_category AS science_category,
                 pi.institution_code AS institution_code,
                 p.status AS status,
                 p.requested_minutes AS requested_minutes,
                 COALESCE(alloc.allocated_minutes, 0) AS allocated_minutes
          FROM proposals p
          JOIN investigators pi ON pi.code = p.pi_code
          LEFT JOIN (SELECT proposal_code,
                            SUM(allocated_minutes) AS allocated_minutes
                     FROM allocations WHERE status = 'awarded'
                     GROUP BY proposal_code) alloc
            ON alloc.proposal_code = p.code
          WHERE (:cycle IS NULL OR p.cycle_code = :cycle)
            AND (:from_ts IS NULL
                 OR COALESCE(p.submitted_at, p.created_at) >= :from_ts)
            AND (:to_ts IS NULL
                 OR COALESCE(p.submitted_at, p.created_at) < :to_ts)
        ),
        proposal_rows AS (
          SELECT 'total' AS dimension, '' AS dimension_key,
                 status, requested_minutes, allocated_minutes FROM population
          UNION ALL
          SELECT 'by_cycle', cycle_code,
                 status, requested_minutes, allocated_minutes FROM population
          UNION ALL
          SELECT 'by_science_category', science_category,
                 status, requested_minutes, allocated_minutes FROM population
          UNION ALL
          SELECT 'by_institution', institution_code,
                 status, requested_minutes, allocated_minutes FROM population
        ),
        review_rows AS (
          SELECT 'total' AS dimension, '' AS dimension_key, r.score AS score
          FROM reviews r JOIN population p ON p.code = r.proposal_code
          UNION ALL
          SELECT 'by_cycle', p.cycle_code, r.score
          FROM reviews r JOIN population p ON p.code = r.proposal_code
          UNION ALL
          SELECT 'by_science_category', p.science_category, r.score
          FROM reviews r JOIN population p ON p.code = r.proposal_code
          UNION ALL
          SELECT 'by_institution', p.institution_code, r.score
          FROM reviews r JOIN population p ON p.code = r.proposal_code
          UNION ALL
          SELECT 'reviews_by_recommendation', r.recommendation, r.score
          FROM reviews r JOIN population p ON p.code = r.proposal_code
        ),
        proposal_groups AS (
          SELECT dimension, dimension_key,
                 COUNT(*) AS total_proposals,
                 COALESCE(SUM(status = 'draft'), 0) AS draft_proposals,
                 COALESCE(SUM(status != 'draft'), 0) AS ever_submitted,
                 COALESCE(SUM(status = 'submitted'), 0) AS submitted_proposals,
                 COALESCE(SUM(status = 'under_review'), 0)
                   AS under_review_proposals,
                 COALESCE(SUM(status = 'accepted'), 0) AS accepted_proposals,
                 COALESCE(SUM(status = 'rejected'), 0) AS rejected_proposals,
                 COALESCE(SUM(status = 'withdrawn'), 0) AS withdrawn_proposals,
                 COALESCE(SUM(requested_minutes), 0) AS requested_minutes,
                 COALESCE(SUM(CASE WHEN status != 'draft'
                                   THEN requested_minutes ELSE 0 END), 0)
                   AS requested_submitted_minutes,
                 COALESCE(SUM(allocated_minutes), 0) AS allocated_minutes
          FROM proposal_rows
          GROUP BY dimension, dimension_key
        ),
        review_groups AS (
          SELECT dimension, dimension_key,
                 COUNT(*) AS review_count,
                 COALESCE(SUM(score), 0) AS review_score_total,
                 MIN(score) AS review_score_min,
                 MAX(score) AS review_score_max
          FROM review_rows
          GROUP BY dimension, dimension_key
        )
        SELECT pg.dimension AS dimension, pg.dimension_key AS dimension_key,
               pg.total_proposals, pg.draft_proposals, pg.ever_submitted,
               pg.submitted_proposals, pg.under_review_proposals,
               pg.accepted_proposals, pg.rejected_proposals,
               pg.withdrawn_proposals, pg.requested_minutes,
               pg.requested_submitted_minutes, pg.allocated_minutes,
               COALESCE(rg.review_count, 0) AS review_count,
               COALESCE(rg.review_score_total, 0) AS review_score_total,
               rg.review_score_min, rg.review_score_max
        FROM proposal_groups pg
        LEFT JOIN review_groups rg
          ON rg.dimension = pg.dimension
         AND rg.dimension_key = pg.dimension_key
        UNION ALL
        SELECT rg.dimension, rg.dimension_key,
               0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
               rg.review_count, rg.review_score_total,
               rg.review_score_min, rg.review_score_max
        FROM review_groups rg
        WHERE rg.dimension = 'reviews_by_recommendation'
        """,
        params,
    )


def proposals_report(
    store: Store, *, cycle_code: str | None = None, window: rp.ReportWindow | None = None
) -> dict[str, object]:
    """Decision counts, demand vs award, and review scores (module doc)."""
    cycle = rp.known_code(store, "observing_cycles", "cycle", cycle_code, "cycle_code")
    window = window or rp.ReportWindow()
    span = window.span()
    limit, offset = window.limit, window.offset
    params: dict[str, object] = {"cycle": cycle, **span.params()}
    rows = _dimension_rows(store, params)
    total_row = next((row for row in rows if row["dimension"] == "total"), {})
    totals = _decorate(total_row, None)
    sections: dict[str, Row] = {}
    for dimension, key in _DIMENSIONS:
        records = [_decorate(row, key) for row in rows if row["dimension"] == dimension]
        records.sort(key=lambda record: str(record[key]))
        sections[dimension] = rp.page_records(records, limit, offset)
    recommendations = [
        {"recommendation": row["dimension_key"], "reviews": int(row["review_count"])}
        for row in rows
        if row["dimension"] == "reviews_by_recommendation"
    ]
    recommendations.sort(key=lambda record: str(record["recommendation"]))
    sections["reviews_by_recommendation"] = rp.page_records(recommendations, limit, offset)
    filters: dict[str, object] = {"cycle_code": cycle, **span.filters()}
    return rp.envelope("proposals", filters, totals, sections)
