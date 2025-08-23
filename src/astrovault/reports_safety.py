"""Safety report: incidents, interlocks, maintenance, condition breaches.

Date attribution: incidents by occurrence, interlocks by engagement,
maintenance windows by start, readings by recording time. Engaged
minutes are ``released_at - engaged_at`` for released interlocks and
``as_of - engaged_at`` for still-engaged ones (``--as-of`` is an ISO
datetime, default now; a bare date is midnight UTC), floored at zero
when ``--as-of`` precedes an engagement. The ``--site`` filter matches
an asset scope at that site: the site itself, its telescopes, and
instruments mounted on them. Conditions breaches compare each reading
against its site's configured thresholds, or the declared defaults for
a site with none (wind 150 tenths, humidity 85, temperature -100 to
300 tenths; see ``site_thresholds``) — at the limit is safe, one unit
over is a breach, exactly as ``conditions evaluate`` judges a single
reading.

Every query below is one literal statement with the site-scope
predicate written out in full; no SQL is assembled from fragments.
Totals sum the grouped section rows (each section groups its
population exactly once), except readings, whose breach counts need
their own whole-population aggregate.
"""

from __future__ import annotations

from typing import Any

from astrovault import reports_common as rp
from astrovault.store import Row, Store
from astrovault.validation_dates import format_datetime, parse_datetime, utc_now


def _records(
    store: Store,
    sql: str,
    params: dict[str, object],
    keys: tuple[str, ...],
    fields: tuple[str, ...],
) -> list[dict[str, Any]]:
    """Grouped section rows, sorted by their keys for paging/totals."""
    rows = store.query(sql, params)
    records = [{**{key: row[key] for key in keys}, **rp.int_fields(row, fields)} for row in rows]
    records.sort(key=lambda record: tuple(str(record[key]) for key in keys))
    return records


def _sum(records: list[dict[str, Any]], field: str) -> int:
    return sum(int(record[field]) for record in records)


def _incident_records(
    store: Store, params: dict[str, object]
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Incidents by severity/status and by scope in one query.

    The site-scope predicate is written once in the population CTE;
    each incident contributes one row per dimension.
    """
    rows = store.query(
        """
        WITH population AS (
          SELECT i.severity AS severity, i.status AS status,
                 i.scope_type AS scope_type, i.scope_code AS scope_code
          FROM incidents i
          WHERE (:site IS NULL
                 OR (i.scope_type = 'site' AND i.scope_code = :site)
                 OR (i.scope_type = 'telescope' AND i.scope_code IN
                     (SELECT code FROM telescopes WHERE site_code = :site))
                 OR (i.scope_type = 'instrument' AND i.scope_code IN
                     (SELECT inst.code FROM instruments inst
                      JOIN telescopes t ON t.code = inst.telescope_code
                      WHERE t.site_code = :site)))
            AND (:from_ts IS NULL OR i.occurred_at >= :from_ts)
            AND (:to_ts IS NULL OR i.occurred_at < :to_ts)
        ),
        dimension_rows AS (
          SELECT 'severity_status' AS dimension, severity AS key_one,
                 status AS key_two, severity, status FROM population
          UNION ALL
          SELECT 'scope', scope_type, scope_code, severity, status
          FROM population
        )
        SELECT dimension, key_one, key_two,
               COUNT(*) AS incidents,
               COALESCE(SUM(status IN ('open', 'investigating')), 0)
                 AS open_incidents,
               COALESCE(SUM(severity = 'critical'), 0) AS critical_incidents
        FROM dimension_rows
        GROUP BY dimension, key_one, key_two
        """,
        params,
    )
    by_severity = [
        {
            "severity": row["key_one"],
            "status": row["key_two"],
            **rp.int_fields(row, ("incidents",)),
        }
        for row in rows
        if row["dimension"] == "severity_status"
    ]
    by_scope = [
        {
            "scope_type": row["key_one"],
            "scope_code": row["key_two"],
            **rp.int_fields(row, ("incidents", "open_incidents", "critical_incidents")),
        }
        for row in rows
        if row["dimension"] == "scope"
    ]
    by_severity.sort(key=lambda record: (str(record["severity"]), str(record["status"])))
    by_scope.sort(key=lambda record: (str(record["scope_type"]), str(record["scope_code"])))
    return by_severity, by_scope


def safety_report(
    store: Store,
    *,
    site_code: str | None = None,
    as_of: str | None = None,
    window: rp.ReportWindow | None = None,
) -> dict[str, object]:
    """Incident/interlock/maintenance/breach aggregates (module doc)."""
    site = rp.known_code(store, "sites", "site", site_code, "site_code")
    window = window or rp.ReportWindow()
    span = window.span()
    limit, offset = window.limit, window.offset
    as_of_moment = parse_datetime(as_of, "as_of") if as_of else utc_now()
    params: dict[str, object] = {
        "site": site,
        "as_of_ts": format_datetime(as_of_moment),
        **span.params(),
    }
    incidents_by_severity, incidents_by_scope = _incident_records(store, params)
    interlocks = _records(
        store,
        """
        SELECT s.scope_type AS scope_type, s.scope_code AS scope_code,
               s.interlock_type AS interlock_type, COUNT(*) AS engagements,
               COALESCE(SUM(s.status = 'engaged'), 0) AS currently_engaged,
               COALESCE(SUM(CASE WHEN COALESCE(s.released_at, :as_of_ts) > s.engaged_at
        THEN CAST((julianday(COALESCE(s.released_at, :as_of_ts))
                   - julianday(s.engaged_at)) * 1440 + 0.5 AS INTEGER)
        ELSE 0 END), 0) AS engaged_minutes
        FROM safety_interlocks s
        WHERE (:site IS NULL OR (s.scope_type = 'site' AND s.scope_code = :site)
        OR (s.scope_type = 'telescope' AND s.scope_code IN
            (SELECT code FROM telescopes WHERE site_code = :site))
        OR (s.scope_type = 'instrument' AND s.scope_code IN
            (SELECT i.code FROM instruments i JOIN telescopes t
             ON t.code = i.telescope_code WHERE t.site_code = :site)))
        AND (:from_ts IS NULL OR s.engaged_at >= :from_ts)
        AND (:to_ts IS NULL OR s.engaged_at < :to_ts)
        GROUP BY s.scope_type, s.scope_code, s.interlock_type
        """,
        params,
        ("scope_type", "scope_code", "interlock_type"),
        ("engagements", "currently_engaged", "engaged_minutes"),
    )
    maintenance = _records(
        store,
        """
        SELECT m.kind AS kind, m.status AS status, COUNT(*) AS windows,
               COALESCE(SUM(CAST((julianday(m.ends_at)
                                  - julianday(m.starts_at))
                                 * 1440 + 0.5 AS INTEGER)), 0)
                 AS planned_minutes,
               COALESCE(SUM(m.blocks_scheduling), 0) AS blocking_windows
        FROM maintenance_windows m
        WHERE (:site IS NULL OR (m.scope_type = 'site' AND m.scope_code = :site)
        OR (m.scope_type = 'telescope' AND m.scope_code IN
            (SELECT code FROM telescopes WHERE site_code = :site))
        OR (m.scope_type = 'instrument' AND m.scope_code IN
            (SELECT i.code FROM instruments i JOIN telescopes t
             ON t.code = i.telescope_code WHERE t.site_code = :site)))
        AND (:from_ts IS NULL OR m.starts_at >= :from_ts)
        AND (:to_ts IS NULL OR m.starts_at < :to_ts)
        GROUP BY m.kind, m.status
        """,
        params,
        ("kind", "status"),
        ("windows", "planned_minutes", "blocking_windows"),
    )
    # One row per site/threshold pair present in range, zero breaches
    # included: the threshold vocabulary is crossed with the readings
    # and each row counts only its own threshold's predicate.
    breaches = _records(
        store,
        """
        SELECT r.site_code AS site_code, t.threshold AS threshold,
               COALESCE(SUM(CASE t.threshold
          WHEN 'wind_speed_ms' THEN (r.wind_speed_tenths > COALESCE(c.max_wind_tenths, 150))
          WHEN 'humidity_percent' THEN (r.humidity_percent > COALESCE(c.max_humidity_percent, 85))
          WHEN 'min_temperature_c' THEN (r.temperature_tenths <
              COALESCE(c.min_temperature_tenths, -100))
          WHEN 'max_temperature_c' THEN (r.temperature_tenths >
              COALESCE(c.max_temperature_tenths, 300))
          ELSE 0 END), 0) AS breaches,
               COUNT(*) AS readings
        FROM environmental_readings r
        LEFT JOIN site_conditions c ON c.site_code = r.site_code
        CROSS JOIN (SELECT 'wind_speed_ms' AS threshold
            UNION ALL SELECT 'humidity_percent' AS threshold
            UNION ALL SELECT 'min_temperature_c' AS threshold
            UNION ALL SELECT 'max_temperature_c' AS threshold) t
        WHERE (:site IS NULL OR r.site_code = :site)
          AND (:from_ts IS NULL OR r.recorded_at >= :from_ts)
        AND (:to_ts IS NULL OR r.recorded_at < :to_ts)
        GROUP BY r.site_code, t.threshold
        """,
        params,
        ("site_code", "threshold"),
        ("breaches", "readings"),
    )
    totals = _totals(store, params, incidents_by_scope, interlocks, maintenance)
    sections: dict[str, Row] = {
        "incidents_by_severity_status": rp.page_records(incidents_by_severity, limit, offset),
        "incidents_by_scope": rp.page_records(incidents_by_scope, limit, offset),
        "interlocks_by_type_scope": rp.page_records(interlocks, limit, offset),
        "maintenance_by_kind_status": rp.page_records(maintenance, limit, offset),
        "breaches_by_site_threshold": rp.page_records(breaches, limit, offset),
    }
    filters: dict[str, object] = {
        "site_code": site,
        **span.filters(),
        "as_of": format_datetime(as_of_moment),
    }
    return rp.envelope("safety", filters, totals, sections)


def _totals(
    store: Store,
    params: dict[str, object],
    incidents_by_scope: list[dict[str, Any]],
    interlocks: list[dict[str, Any]],
    maintenance: list[dict[str, Any]],
) -> dict[str, Any]:
    """Whole-report totals: section sums plus the readings aggregate."""
    totals: dict[str, Any] = {
        "incidents": _sum(incidents_by_scope, "incidents"),
        "open_incidents": _sum(incidents_by_scope, "open_incidents"),
        "critical_incidents": _sum(incidents_by_scope, "critical_incidents"),
        "interlock_engagements": _sum(interlocks, "engagements"),
        "currently_engaged": _sum(interlocks, "currently_engaged"),
        "engaged_minutes": _sum(interlocks, "engaged_minutes"),
        "maintenance_windows": _sum(maintenance, "windows"),
        "live_windows": sum(
            int(record["windows"])
            for record in maintenance
            if record["status"] in ("planned", "active")
        ),
        "maintenance_planned_minutes": _sum(maintenance, "planned_minutes"),
    }
    readings = store.query_one(
        """
        SELECT COUNT(*) AS readings,
               COALESCE(SUM((r.wind_speed_tenths > COALESCE(c.max_wind_tenths, 150))
           OR (r.humidity_percent > COALESCE(c.max_humidity_percent, 85))
           OR (r.temperature_tenths <
              COALESCE(c.min_temperature_tenths, -100))
           OR (r.temperature_tenths >
              COALESCE(c.max_temperature_tenths, 300))), 0) AS breach_readings,
               COALESCE(SUM((r.wind_speed_tenths > COALESCE(c.max_wind_tenths, 150))
             + (r.humidity_percent > COALESCE(c.max_humidity_percent, 85))
             + (r.temperature_tenths <
              COALESCE(c.min_temperature_tenths, -100))
             + (r.temperature_tenths >
              COALESCE(c.max_temperature_tenths, 300))), 0) AS breaches
        FROM environmental_readings r
        LEFT JOIN site_conditions c ON c.site_code = r.site_code
        WHERE (:site IS NULL OR r.site_code = :site)
          AND (:from_ts IS NULL OR r.recorded_at >= :from_ts)
        AND (:to_ts IS NULL OR r.recorded_at < :to_ts)
        """,
        params,
    )
    totals.update(rp.merge_totals(readings))
    return totals
