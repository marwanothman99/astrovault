"""Night schedule report: one site's runs on one UTC date.

Runs are attributed to the UTC date they start on (a run crossing midnight
belongs to the evening it began). Totals are computed set-based in SQL:
scheduled minutes still to come, completed minutes actually used, and
target-plan counts by outcome.
"""

from __future__ import annotations

from astrovault.runs import DURATION_SQL, enrich_run
from astrovault.store import Row, Store
from astrovault.validation_dates import parse_date
from astrovault.validation_text import require_code

_DAY_WHERE = "WHERE t.site_code = ? AND substr(r.starts_at, 1, 10) = ?"
_DAY_JOIN = "FROM observing_runs r JOIN telescopes t ON t.code = r.telescope_code "


def night_schedule(store: Store, *, site_code: str, on_date: str) -> dict[str, object]:
    site_code = require_code(site_code, "site_code")
    store.fetch("sites", site_code, "site")
    day = parse_date(on_date, "date").isoformat()
    rows = [
        enrich_run(dict(row))
        for row in store.conn.execute(
            "SELECT r.*, t.hourly_rate_cents, "
            "COALESCE(tc.target_count, 0) AS target_count "
            + _DAY_JOIN
            + "LEFT JOIN (SELECT run_code, COUNT(*) AS target_count "
            "FROM run_targets GROUP BY run_code) tc ON tc.run_code = r.code "
            + _DAY_WHERE
            + " ORDER BY r.starts_at, r.code",
            (site_code, day),
        ).fetchall()
    ]
    totals_row = store.query_one(
        "SELECT COUNT(*) AS run_count, "
        f"COALESCE(SUM(CASE WHEN r.status IN ('scheduled', 'in_progress') "
        f"THEN {DURATION_SQL} "
        "ELSE 0 END), 0) AS scheduled_minutes, "
        "COALESCE(SUM(CASE WHEN r.status = 'completed' "
        "THEN COALESCE(r.actual_minutes, "
        f"{DURATION_SQL}) "
        "ELSE 0 END), 0) AS completed_minutes, "
        "COALESCE(SUM(r.status = 'weather_lost'), 0) AS weather_lost_runs, "
        "COALESCE(SUM(r.status = 'cancelled'), 0) AS cancelled_runs, "
        "COALESCE(SUM(r.status = 'interrupted'), 0) AS interrupted_runs " + _DAY_JOIN + _DAY_WHERE,
        (site_code, day),
    )
    target_row = store.query_one(
        "SELECT COUNT(*) AS targets_total, "
        "COALESCE(SUM(rt.status = 'planned'), 0) AS targets_planned, "
        "COALESCE(SUM(rt.status = 'observed'), 0) AS targets_observed, "
        "COALESCE(SUM(rt.status = 'skipped'), 0) AS targets_skipped "
        + _DAY_JOIN
        + "JOIN run_targets rt ON rt.run_code = r.code "
        + _DAY_WHERE,
        (site_code, day),
    )
    totals: Row = {}
    for source in (totals_row, target_row):
        for key, value in (source or {}).items():
            totals[key] = int(value)
    return {"site_code": site_code, "date": day, "runs": rows, "totals": totals}
