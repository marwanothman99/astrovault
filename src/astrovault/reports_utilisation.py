"""Utilisation report: allocated time vs what runs actually did.

One row per telescope, per site, and per cycle, plus whole-report totals.
Allocated minutes are the currently ``awarded`` allocations matching the
site/telescope/cycle filters — an allocation belongs to its proposal's
cycle, which is its period, so the date range does not bound allocations;
it bounds runs by their UTC start. Declined/expired allocations hold no
time and are excluded. Run minutes are exact integers: planned window
duration, except completed runs, which count their actual minutes
(falling back to the window when no actual figure was recorded) — the
same accounting the allocation cap uses.

Interrupted runs (target-of-opportunity overrides) count their actual
minutes, like completed runs. Rates (basis points, round-half-even,
zero denominator = 0): ``completion_rate_bps`` and
``weather_loss_rate_bps`` share the terminal denominator (completed +
weather-lost + cancelled + interrupted runs);
``actual_vs_allocated_bps`` is completed minutes over allocated minutes.

Totals and all three sections come from one literal
dimension-union statement over the union of the allocation and run
key sets, so a telescope/site/cycle with allocations but no runs in
range (or runs whose allocation was later declined) still gets its
row, zero-filled. No SQL is assembled from fragments.
"""

from __future__ import annotations

from typing import Any

from astrovault import reports_common as rp
from astrovault.store import Row, Store

_RUN_FIELDS = (
    "total_runs",
    "scheduled_runs",
    "scheduled_minutes",
    "in_progress_runs",
    "in_progress_minutes",
    "completed_runs",
    "completed_minutes",
    "weather_lost_runs",
    "weather_lost_minutes",
    "cancelled_runs",
    "cancelled_minutes",
    "interrupted_runs",
    "interrupted_minutes",
)


def _decorate(row: Row, keys: tuple[str, ...]) -> dict[str, Any]:
    record: dict[str, Any] = {key: row[key] for key in keys}
    record.update(rp.int_fields(row, ("allocated_minutes", *_RUN_FIELDS)))
    terminal = (
        record["completed_runs"]
        + record["weather_lost_runs"]
        + record["cancelled_runs"]
        + record["interrupted_runs"]
    )
    record["terminal_runs"] = terminal
    record["completion_rate_bps"] = rp.basis_points(record["completed_runs"], terminal)
    record["weather_loss_rate_bps"] = rp.basis_points(record["weather_lost_runs"], terminal)
    record["actual_vs_allocated_bps"] = rp.basis_points(
        record["completed_minutes"], record["allocated_minutes"]
    )
    return record


_DIMENSIONS = (
    ("by_telescope", ("site_code", "telescope_code")),
    ("by_site", ("site_code",)),
    ("by_cycle", ("cycle_code",)),
)


def _dimension_rows(store: Store, params: dict[str, object]) -> list[Row]:
    """Totals/by-telescope/by-site/by-cycle in one dimension-union query."""
    return store.query(
        """
        WITH allocation_pop AS (
          SELECT t.site_code AS site_code, a.telescope_code AS telescope_code,
                 p.cycle_code AS cycle_code,
                 a.allocated_minutes AS allocated_minutes
          FROM allocations a
          JOIN proposals p ON p.code = a.proposal_code
          JOIN telescopes t ON t.code = a.telescope_code
          WHERE a.status = 'awarded'
            AND (:site IS NULL OR t.site_code = :site)
            AND (:telescope IS NULL OR a.telescope_code = :telescope)
            AND (:cycle IS NULL OR p.cycle_code = :cycle)
        ),
        run_pop AS (
          SELECT t.site_code AS site_code, r.telescope_code AS telescope_code,
                 p.cycle_code AS cycle_code, r.status AS status,
                 CAST((julianday(r.ends_at) - julianday(r.starts_at))
                      * 1440 + 0.5 AS INTEGER) AS window_minutes,
                 COALESCE(r.actual_minutes,
                          CAST((julianday(r.ends_at) - julianday(r.starts_at))
                               * 1440 + 0.5 AS INTEGER)) AS actual_minutes
          FROM observing_runs r
          JOIN allocations a ON a.id = r.allocation_id
          JOIN proposals p ON p.code = a.proposal_code
          JOIN telescopes t ON t.code = r.telescope_code
          WHERE (:site IS NULL OR t.site_code = :site)
            AND (:telescope IS NULL OR r.telescope_code = :telescope)
            AND (:cycle IS NULL OR p.cycle_code = :cycle)
            AND (:from_ts IS NULL OR r.starts_at >= :from_ts)
            AND (:to_ts IS NULL OR r.starts_at < :to_ts)
        ),
        allocation_rows AS (
          SELECT 'total' AS dimension, NULL AS site_code,
                 NULL AS telescope_code, NULL AS cycle_code,
                 allocated_minutes FROM allocation_pop
          UNION ALL
          SELECT 'by_telescope', site_code, telescope_code, NULL,
                 allocated_minutes FROM allocation_pop
          UNION ALL
          SELECT 'by_site', site_code, NULL, NULL,
                 allocated_minutes FROM allocation_pop
          UNION ALL
          SELECT 'by_cycle', NULL, NULL, cycle_code,
                 allocated_minutes FROM allocation_pop
        ),
        run_rows AS (
          SELECT 'total' AS dimension, NULL AS site_code,
                 NULL AS telescope_code, NULL AS cycle_code,
                 status, window_minutes, actual_minutes FROM run_pop
          UNION ALL
          SELECT 'by_telescope', site_code, telescope_code, NULL,
                 status, window_minutes, actual_minutes FROM run_pop
          UNION ALL
          SELECT 'by_site', site_code, NULL, NULL,
                 status, window_minutes, actual_minutes FROM run_pop
          UNION ALL
          SELECT 'by_cycle', NULL, NULL, cycle_code,
                 status, window_minutes, actual_minutes FROM run_pop
        ),
        keys AS (
          SELECT dimension, site_code, telescope_code, cycle_code
          FROM allocation_rows
          UNION
          SELECT dimension, site_code, telescope_code, cycle_code
          FROM run_rows
        ),
        allocation_groups AS (
          SELECT dimension, site_code, telescope_code, cycle_code,
                 SUM(allocated_minutes) AS allocated_minutes
          FROM allocation_rows
          GROUP BY dimension, site_code, telescope_code, cycle_code
        ),
        run_groups AS (
          SELECT dimension, site_code, telescope_code, cycle_code,
                 COUNT(*) AS total_runs,
                 COALESCE(SUM(status = 'scheduled'), 0) AS scheduled_runs,
                 COALESCE(SUM(CASE WHEN status = 'scheduled'
                                   THEN window_minutes ELSE 0 END), 0)
                   AS scheduled_minutes,
                 COALESCE(SUM(status = 'in_progress'), 0) AS in_progress_runs,
                 COALESCE(SUM(CASE WHEN status = 'in_progress'
                                   THEN window_minutes ELSE 0 END), 0)
                   AS in_progress_minutes,
                 COALESCE(SUM(status = 'completed'), 0) AS completed_runs,
                 COALESCE(SUM(CASE WHEN status = 'completed'
                                   THEN actual_minutes ELSE 0 END), 0)
                   AS completed_minutes,
                 COALESCE(SUM(status = 'weather_lost'), 0) AS weather_lost_runs,
                 COALESCE(SUM(CASE WHEN status = 'weather_lost'
                                   THEN window_minutes ELSE 0 END), 0)
                   AS weather_lost_minutes,
                 COALESCE(SUM(status = 'cancelled'), 0) AS cancelled_runs,
                 COALESCE(SUM(CASE WHEN status = 'cancelled'
                                   THEN window_minutes ELSE 0 END), 0)
                   AS cancelled_minutes,
                 COALESCE(SUM(status = 'interrupted'), 0) AS interrupted_runs,
                 COALESCE(SUM(CASE WHEN status = 'interrupted'
                                   THEN actual_minutes ELSE 0 END), 0)
                   AS interrupted_minutes
          FROM run_rows
          GROUP BY dimension, site_code, telescope_code, cycle_code
        )
        SELECT keys.dimension AS dimension, keys.site_code AS site_code,
               keys.telescope_code AS telescope_code,
               keys.cycle_code AS cycle_code,
               COALESCE(alloc.allocated_minutes, 0) AS allocated_minutes,
               COALESCE(run.total_runs, 0) AS total_runs,
               COALESCE(run.scheduled_runs, 0) AS scheduled_runs,
               COALESCE(run.scheduled_minutes, 0) AS scheduled_minutes,
               COALESCE(run.in_progress_runs, 0) AS in_progress_runs,
               COALESCE(run.in_progress_minutes, 0) AS in_progress_minutes,
               COALESCE(run.completed_runs, 0) AS completed_runs,
               COALESCE(run.completed_minutes, 0) AS completed_minutes,
               COALESCE(run.weather_lost_runs, 0) AS weather_lost_runs,
               COALESCE(run.weather_lost_minutes, 0) AS weather_lost_minutes,
               COALESCE(run.cancelled_runs, 0) AS cancelled_runs,
               COALESCE(run.cancelled_minutes, 0) AS cancelled_minutes,
               COALESCE(run.interrupted_runs, 0) AS interrupted_runs,
               COALESCE(run.interrupted_minutes, 0) AS interrupted_minutes
        FROM keys
        LEFT JOIN allocation_groups alloc
          ON alloc.dimension = keys.dimension
         AND alloc.site_code IS keys.site_code
         AND alloc.telescope_code IS keys.telescope_code
         AND alloc.cycle_code IS keys.cycle_code
        LEFT JOIN run_groups run
          ON run.dimension = keys.dimension
         AND run.site_code IS keys.site_code
         AND run.telescope_code IS keys.telescope_code
         AND run.cycle_code IS keys.cycle_code
        """,
        params,
    )


def utilisation_report(
    store: Store,
    *,
    site_code: str | None = None,
    telescope_code: str | None = None,
    cycle_code: str | None = None,
    window: rp.ReportWindow | None = None,
) -> dict[str, object]:
    """Allocated vs run minutes per telescope/site/cycle (see module doc)."""
    site = rp.known_code(store, "sites", "site", site_code, "site_code")
    telescope = rp.known_code(store, "telescopes", "telescope", telescope_code, "telescope_code")
    cycle = rp.known_code(store, "observing_cycles", "cycle", cycle_code, "cycle_code")
    window = window or rp.ReportWindow()
    span = window.span()
    limit, offset = window.limit, window.offset
    params: dict[str, object] = {
        "site": site,
        "telescope": telescope,
        "cycle": cycle,
        **span.params(),
    }
    rows = _dimension_rows(store, params)
    total_row = next((row for row in rows if row["dimension"] == "total"), {})
    totals = _decorate(total_row, ())
    sections: dict[str, Row] = {}
    for dimension, keys in _DIMENSIONS:
        records = [_decorate(row, keys) for row in rows if row["dimension"] == dimension]
        records.sort(key=lambda record: tuple(str(record[key]) for key in keys))
        sections[dimension] = rp.page_records(records, limit, offset)
    filters: dict[str, object] = {
        "site_code": site,
        "telescope_code": telescope,
        "cycle_code": cycle,
        **span.filters(),
    }
    return rp.envelope("utilisation", filters, totals, sections)
