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
"""

from __future__ import annotations

from typing import Any

from astrovault import reports_common as rp
from astrovault.runs import DURATION_SQL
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

# Grouping dimensions: (key columns, allocation key exprs, run key exprs).
# Static SQL fragments only; filter values are always bound parameters.
_DIMENSIONS: dict[str, tuple[tuple[str, ...], str, str]] = {
    "by_telescope": (
        ("site_code", "telescope_code"),
        "t.site_code, a.telescope_code",
        "t.site_code, r.telescope_code",
    ),
    "by_site": (("site_code",), "t.site_code", "t.site_code"),
    "by_cycle": (("cycle_code",), "p.cycle_code", "p.cycle_code"),
}

_ALLOC_FROM = (
    "FROM allocations a JOIN proposals p ON p.code = a.proposal_code "
    "JOIN telescopes t ON t.code = a.telescope_code "
)
_RUN_FROM = (
    "FROM observing_runs r JOIN allocations a ON a.id = r.allocation_id "
    "JOIN proposals p ON p.code = a.proposal_code "
    "JOIN telescopes t ON t.code = r.telescope_code "
)
_FILTERS = (
    "(:site IS NULL OR t.site_code = :site) "
    "AND (:telescope IS NULL OR {tel} = :telescope) "
    "AND (:cycle IS NULL OR p.cycle_code = :cycle)"
)


def _run_aggregates() -> str:
    parts = ["COUNT(*) AS total_runs"]
    for status, label in (
        ("scheduled", "scheduled"),
        ("in_progress", "in_progress"),
        ("weather_lost", "weather_lost"),
        ("cancelled", "cancelled"),
    ):
        parts.append(f"COALESCE(SUM(r.status = '{status}'), 0) AS {label}_runs")
        parts.append(
            f"COALESCE(SUM(CASE WHEN r.status = '{status}' THEN {DURATION_SQL} "
            f"ELSE 0 END), 0) AS {label}_minutes"
        )
    for status in ("completed", "interrupted"):
        parts.append(f"COALESCE(SUM(r.status = '{status}'), 0) AS {status}_runs")
        parts.append(
            f"COALESCE(SUM(CASE WHEN r.status = '{status}' "
            f"THEN COALESCE(r.actual_minutes, {DURATION_SQL}) ELSE 0 END), 0) "
            f"AS {status}_minutes"
        )
    return ", ".join(parts)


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


def _section_sql(keys: tuple[str, ...], alloc_keys: str, run_keys: str) -> str:
    """Grouped allocated+run aggregates over the union of both key sets.

    A telescope/site/cycle with allocations but no runs in range (or runs
    whose allocation was later declined) still gets its row, with the
    missing side zero-filled.
    """
    run_columns = ", ".join(f"COALESCE(run.{field}, 0) AS {field}" for field in _RUN_FIELDS)
    alloc_where = "WHERE a.status = 'awarded' AND " + _FILTERS.format(tel="a.telescope_code")
    run_where = (
        "WHERE " + _FILTERS.format(tel="r.telescope_code") + f" AND {rp.ts_in_range('r.starts_at')}"
    )
    return (
        f"SELECT {', '.join(f'keys.{key} AS {key}' for key in keys)}, "  # noqa: S608
        "COALESCE(alloc.allocated_minutes, 0) AS allocated_minutes, "
        f"{run_columns} FROM ("
        f"SELECT {alloc_keys} {_ALLOC_FROM}{alloc_where} GROUP BY {alloc_keys} "
        f"UNION SELECT {run_keys} {_RUN_FROM}{run_where} GROUP BY {run_keys}"
        ") keys LEFT JOIN ("
        f"SELECT {alloc_keys}, SUM(a.allocated_minutes) AS allocated_minutes "
        f"{_ALLOC_FROM}{alloc_where} GROUP BY {alloc_keys}) alloc ON "
        + " AND ".join(f"alloc.{key} = keys.{key}" for key in keys)
        + " LEFT JOIN ("
        f"SELECT {run_keys}, {_run_aggregates()} "
        f"{_RUN_FROM}{run_where} GROUP BY {run_keys}) run ON "
        + " AND ".join(f"run.{key} = keys.{key}" for key in keys)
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
    sections: dict[str, Row] = {}
    for name, (keys, alloc_keys, run_keys) in _DIMENSIONS.items():
        rows, total = rp.paged_section(
            store,
            _section_sql(keys, alloc_keys, run_keys),
            params,
            order_by=", ".join(keys),
            page=(limit, offset),
        )
        sections[name] = rp.section([_decorate(row, keys) for row in rows], total, limit, offset)
    allocated = store.query_one(
        "SELECT COALESCE(SUM(a.allocated_minutes), 0) AS allocated_minutes "
        + _ALLOC_FROM
        + "WHERE a.status = 'awarded' AND "
        + _FILTERS.format(tel="a.telescope_code"),
        params,
    )
    runs = store.query_one(
        f"SELECT {_run_aggregates()} "
        + _RUN_FROM
        + "WHERE "
        + _FILTERS.format(tel="r.telescope_code")
        + f" AND {rp.ts_in_range('r.starts_at')}",
        params,
    )
    totals = _decorate({**(runs or {}), **(allocated or {})}, ())
    filters: dict[str, object] = {
        "site_code": site,
        "telescope_code": telescope,
        "cycle_code": cycle,
        **span.filters(),
    }
    return rp.envelope("utilisation", filters, totals, sections)
