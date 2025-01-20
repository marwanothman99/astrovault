"""Observers report: what each investigator observed, proposed, reviewed.

Every investigator is listed (zero-filled), optionally filtered to one
institution. Date attribution: runs by start, proposals by submission
(drafts by creation, as in the proposals report), reviews by creation.
Run minutes are window minutes, with completed runs also reporting
their actual minutes separately; targets observed are distinct targets
with an ``observed`` outcome on the investigator's runs in range.
"""

from __future__ import annotations

from typing import Any

from astrovault import reports_common as rp
from astrovault.runs import DURATION_SQL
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

_RUN_AGG = (
    "SELECT r.observer_code AS investigator_code, COUNT(*) AS runs, "  # noqa: S608
    "COALESCE(SUM(r.status = 'completed'), 0) AS completed_runs, "
    "COALESCE(SUM(r.status = 'weather_lost'), 0) AS weather_lost_runs, "
    "COALESCE(SUM(r.status = 'cancelled'), 0) AS cancelled_runs, "
    "COALESCE(SUM(r.status = 'interrupted'), 0) AS interrupted_runs, "
    f"COALESCE(SUM({DURATION_SQL}), 0) AS run_window_minutes, "
    "COALESCE(SUM(CASE WHEN r.status = 'completed' "
    f"THEN COALESCE(r.actual_minutes, {DURATION_SQL}) ELSE 0 END), 0) "
    "AS observed_minutes FROM observing_runs r WHERE "
    + rp.ts_in_range("r.starts_at")
    + " GROUP BY r.observer_code"
)
_TARGET_AGG = (
    "SELECT r.observer_code AS investigator_code, "  # noqa: S608
    "COUNT(DISTINCT rt.target_code) AS targets_observed, "
    "COUNT(*) AS target_observations FROM run_targets rt "
    "JOIN observing_runs r ON r.code = rt.run_code "
    "WHERE rt.status = 'observed' AND "
    + rp.ts_in_range("r.starts_at")
    + " GROUP BY r.observer_code"
)
_EXPOSURE_AGG = (
    "SELECT r.observer_code AS investigator_code, COUNT(*) AS exposures_captured "
    "FROM exposures e JOIN observing_runs r ON r.code = e.run_code "
    "WHERE e.status = 'captured' AND " + rp.ts_in_range("r.starts_at") + " GROUP BY r.observer_code"
)
_PI_AGG = (
    "SELECT pi_code AS investigator_code, COUNT(*) AS proposals_as_pi "
    "FROM proposals WHERE "
    + rp.ts_in_range("COALESCE(submitted_at, created_at)")
    + " GROUP BY pi_code"
)
_CO_AGG = (
    "SELECT c.investigator_code AS investigator_code, "
    "COUNT(*) AS proposals_as_co_investigator "
    "FROM proposal_co_investigators c JOIN proposals p ON p.code = c.proposal_code "
    "WHERE "
    + rp.ts_in_range("COALESCE(p.submitted_at, p.created_at)")
    + " GROUP BY c.investigator_code"
)
_REVIEW_AGG = (
    "SELECT reviewer_code AS investigator_code, COUNT(*) AS reviews_done, "  # noqa: S608
    "COALESCE(SUM(score), 0) AS review_score_total FROM reviews WHERE "
    + rp.ts_in_range("created_at")
    + " GROUP BY reviewer_code"
)
_JOINS = (
    f"LEFT JOIN ({_RUN_AGG}) run ON run.investigator_code = inv.code "
    f"LEFT JOIN ({_TARGET_AGG}) tgt ON tgt.investigator_code = inv.code "
    f"LEFT JOIN ({_EXPOSURE_AGG}) exp ON exp.investigator_code = inv.code "
    f"LEFT JOIN ({_PI_AGG}) pi ON pi.investigator_code = inv.code "
    f"LEFT JOIN ({_CO_AGG}) co ON co.investigator_code = inv.code "
    f"LEFT JOIN ({_REVIEW_AGG}) rev ON rev.investigator_code = inv.code"
)
_COLUMNS = (
    "COALESCE(run.runs, 0) AS runs, "
    "COALESCE(run.completed_runs, 0) AS completed_runs, "
    "COALESCE(run.weather_lost_runs, 0) AS weather_lost_runs, "
    "COALESCE(run.cancelled_runs, 0) AS cancelled_runs, "
    "COALESCE(run.interrupted_runs, 0) AS interrupted_runs, "
    "COALESCE(run.run_window_minutes, 0) AS run_window_minutes, "
    "COALESCE(run.observed_minutes, 0) AS observed_minutes, "
    "COALESCE(tgt.targets_observed, 0) AS targets_observed, "
    "COALESCE(tgt.target_observations, 0) AS target_observations, "
    "COALESCE(exp.exposures_captured, 0) AS exposures_captured, "
    "COALESCE(pi.proposals_as_pi, 0) AS proposals_as_pi, "
    "COALESCE(co.proposals_as_co_investigator, 0) "
    "AS proposals_as_co_investigator, "
    "COALESCE(rev.reviews_done, 0) AS reviews_done, "
    "COALESCE(rev.review_score_total, 0) AS review_score_total"
)
_WHERE = "WHERE " + rp.optional_equals("inv.institution_code", "institution")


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
    rows, total = rp.paged_section(
        store,
        "SELECT inv.code AS investigator_code, "  # noqa: S608
        f"inv.institution_code AS institution_code, {_COLUMNS} "
        f"FROM investigators inv {_JOINS} {_WHERE}",
        params,
        order_by="investigator_code",
        page=(limit, offset),
    )
    records = [_decorate(row, with_identity=True) for row in rows]
    # Totals sum the per-investigator rows in SQL; each aggregate join
    # yields at most one row per investigator (they group by it), so the
    # sums cannot double-count. Distinct targets are counted separately
    # because one target observed by two investigators is still one.
    summed = store.query_one(
        "SELECT COUNT(*) AS investigators, "  # noqa: S608
        + ", ".join(f"COALESCE(SUM({field}), 0) AS {field}" for field in _FIELDS)
        + " FROM (SELECT "
        + _COLUMNS
        + f" FROM investigators inv {_JOINS} {_WHERE})",
        params,
    )
    totals: dict[str, Any] = {
        "investigators": int(summed["investigators"]) if summed else 0,
        **_decorate(summed or {}, with_identity=False),
    }
    distinct = store.query_one(
        "SELECT COUNT(DISTINCT rt.target_code) AS distinct_targets_observed "
        "FROM run_targets rt JOIN observing_runs r ON r.code = rt.run_code "
        "JOIN investigators inv ON inv.code = r.observer_code "
        "WHERE rt.status = 'observed' AND "
        + rp.optional_equals("inv.institution_code", "institution")
        + " AND "
        + rp.ts_in_range("r.starts_at"),
        params,
    )
    totals.update(rp.int_fields(distinct, ("distinct_targets_observed",)))
    sections = {"by_investigator": rp.section(records, total, limit, offset)}
    filters: dict[str, object] = {"institution_code": institution, **span.filters()}
    return rp.envelope("observers", filters, totals, sections)
