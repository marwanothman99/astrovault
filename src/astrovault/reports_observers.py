"""Observers report: what each investigator observed, proposed, reviewed.

Every investigator is listed (zero-filled), optionally filtered to one
institution. Date attribution: runs by start, proposals by submission
(drafts by creation, as in the proposals report), reviews by creation.
Run minutes are window minutes, with completed runs also reporting
their actual minutes separately; targets observed are distinct targets
with an ``observed`` outcome on the investigator's runs in range.

One literal statement built on named aggregate CTEs returns every
investigator row; totals sum those grouped rows and the section
pages them, so the aggregate CTEs are written once. No SQL is
assembled from fragments.
"""

from __future__ import annotations

from typing import Any

from astrovault import reports_common as rp
from astrovault.store import Store

_FIELDS = (
    "runs",
    "completed_runs",
    "weather_lost_runs",
    "cancelled_runs",
    "interrupted_runs",
    "run_window_minutes",
    "observed_minutes",
    "targets_observed",
    "target_observations",
    "exposures_captured",
    "proposals_as_pi",
    "proposals_as_co_investigator",
    "reviews_done",
    "review_score_total",
)


def _decorate(row: dict[str, Any], *, with_identity: bool) -> dict[str, Any]:
    record: dict[str, Any] = {}
    if with_identity:
        record["investigator_code"] = row["investigator_code"]
        record["institution_code"] = row["institution_code"]
    record.update(rp.int_fields(row, _FIELDS))
    record["review_score_mean_tenths"] = rp.mean_tenths(
        record["review_score_total"], record["reviews_done"]
    )
    return record


def observers_report(
    store: Store, *, institution_code: str | None = None, window: rp.ReportWindow | None = None
) -> dict[str, object]:
    """Per-investigator observing/proposing/reviewing (module doc)."""
    institution = rp.known_code(
        store, "institutions", "institution", institution_code, "institution_code"
    )
    window = window or rp.ReportWindow()
    span = window.span()
    limit, offset = window.limit, window.offset
    params: dict[str, object] = {"institution": institution, **span.params()}
    rows = store.query(
        """
        WITH run_agg AS (
          SELECT r.observer_code AS investigator_code, COUNT(*) AS runs,
                 COALESCE(SUM(r.status = 'completed'), 0) AS completed_runs,
                 COALESCE(SUM(r.status = 'weather_lost'), 0)
                   AS weather_lost_runs,
                 COALESCE(SUM(r.status = 'cancelled'), 0) AS cancelled_runs,
                 COALESCE(SUM(r.status = 'interrupted'), 0)
                   AS interrupted_runs,
                 COALESCE(SUM(CAST((julianday(r.ends_at)
                                   - julianday(r.starts_at)) * 1440 + 0.5
                                  AS INTEGER)), 0) AS run_window_minutes,
                 COALESCE(SUM(CASE WHEN r.status = 'completed'
                                   THEN COALESCE(r.actual_minutes,
                                                 CAST((julianday(r.ends_at)
                                                       - julianday(r.starts_at))
                                                      * 1440 + 0.5 AS INTEGER))
                                   ELSE 0 END), 0) AS observed_minutes
          FROM observing_runs r
          WHERE (:from_ts IS NULL OR r.starts_at >= :from_ts)
                 AND (:to_ts IS NULL OR r.starts_at < :to_ts)
          GROUP BY r.observer_code
        ),
        target_agg AS (
          SELECT r.observer_code AS investigator_code,
                 COUNT(DISTINCT rt.target_code) AS targets_observed,
                 COUNT(*) AS target_observations
          FROM run_targets rt
          JOIN observing_runs r ON r.code = rt.run_code
          WHERE rt.status = 'observed'
            AND (:from_ts IS NULL OR r.starts_at >= :from_ts)
                 AND (:to_ts IS NULL OR r.starts_at < :to_ts)
          GROUP BY r.observer_code
        ),
        exposure_agg AS (
          SELECT r.observer_code AS investigator_code,
                 COUNT(*) AS exposures_captured
          FROM exposures e
          JOIN observing_runs r ON r.code = e.run_code
          WHERE e.status = 'captured'
            AND (:from_ts IS NULL OR r.starts_at >= :from_ts)
                 AND (:to_ts IS NULL OR r.starts_at < :to_ts)
          GROUP BY r.observer_code
        ),
        pi_agg AS (
          SELECT pi_code AS investigator_code, COUNT(*) AS proposals_as_pi
          FROM proposals
          WHERE (:from_ts IS NULL OR COALESCE(submitted_at, created_at) >= :from_ts)
                 AND (:to_ts IS NULL OR COALESCE(submitted_at, created_at) < :to_ts)
          GROUP BY pi_code
        ),
        co_agg AS (
          SELECT c.investigator_code AS investigator_code,
                 COUNT(*) AS proposals_as_co_investigator
          FROM proposal_co_investigators c
          JOIN proposals p ON p.code = c.proposal_code
          WHERE (:from_ts IS NULL OR COALESCE(p.submitted_at, p.created_at) >= :from_ts)
                 AND (:to_ts IS NULL OR COALESCE(p.submitted_at, p.created_at) < :to_ts)
          GROUP BY c.investigator_code
        ),
        review_agg AS (
          SELECT reviewer_code AS investigator_code,
                 COUNT(*) AS reviews_done,
                 COALESCE(SUM(score), 0) AS review_score_total
          FROM reviews
          WHERE (:from_ts IS NULL OR created_at >= :from_ts)
                 AND (:to_ts IS NULL OR created_at < :to_ts)
          GROUP BY reviewer_code
        ),
        per_investigator AS (
          SELECT inv.code AS investigator_code,
                 inv.institution_code AS institution_code,
                 COALESCE(run.runs, 0) AS runs,
                 COALESCE(run.completed_runs, 0) AS completed_runs,
                 COALESCE(run.weather_lost_runs, 0) AS weather_lost_runs,
                 COALESCE(run.cancelled_runs, 0) AS cancelled_runs,
                 COALESCE(run.interrupted_runs, 0) AS interrupted_runs,
                 COALESCE(run.run_window_minutes, 0) AS run_window_minutes,
                 COALESCE(run.observed_minutes, 0) AS observed_minutes,
                 COALESCE(tgt.targets_observed, 0) AS targets_observed,
                 COALESCE(tgt.target_observations, 0) AS target_observations,
                 COALESCE(exp.exposures_captured, 0) AS exposures_captured,
                 COALESCE(pi.proposals_as_pi, 0) AS proposals_as_pi,
                 COALESCE(co.proposals_as_co_investigator, 0)
                   AS proposals_as_co_investigator,
                 COALESCE(rev.reviews_done, 0) AS reviews_done,
                 COALESCE(rev.review_score_total, 0) AS review_score_total
          FROM investigators inv
          LEFT JOIN run_agg run ON run.investigator_code = inv.code
          LEFT JOIN target_agg tgt ON tgt.investigator_code = inv.code
          LEFT JOIN exposure_agg exp ON exp.investigator_code = inv.code
          LEFT JOIN pi_agg pi ON pi.investigator_code = inv.code
          LEFT JOIN co_agg co ON co.investigator_code = inv.code
          LEFT JOIN review_agg rev ON rev.investigator_code = inv.code
          WHERE (:institution IS NULL OR inv.institution_code = :institution)
        )
        SELECT * FROM per_investigator ORDER BY investigator_code
        """,
        params,
    )
    records = [_decorate(row, with_identity=True) for row in rows]
    # Totals sum the per-investigator grouped rows; each aggregate
    # CTE yields at most one row per investigator (they group by it),
    # so the sums cannot double-count. Distinct targets are counted
    # separately because one target observed by two investigators is
    # still one.
    summed = {field: sum(int(record[field]) for record in records) for field in _FIELDS}
    totals: dict[str, Any] = {
        "investigators": len(records),
        **_decorate(summed, with_identity=False),
    }
    distinct = store.query_one(
        """
        SELECT COUNT(DISTINCT rt.target_code) AS distinct_targets_observed
        FROM run_targets rt
        JOIN observing_runs r ON r.code = rt.run_code
        JOIN investigators inv ON inv.code = r.observer_code
        WHERE rt.status = 'observed'
          AND (:institution IS NULL OR inv.institution_code = :institution)
          AND (:from_ts IS NULL OR r.starts_at >= :from_ts)
          AND (:to_ts IS NULL OR r.starts_at < :to_ts)
        """,
        params,
    )
    totals.update(rp.int_fields(distinct, ("distinct_targets_observed",)))
    sections = {"by_investigator": rp.page_records(records, limit, offset)}
    filters: dict[str, object] = {"institution_code": institution, **span.filters()}
    return rp.envelope("observers", filters, totals, sections)
