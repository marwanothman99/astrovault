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
a site with none — at the limit is safe, one unit over is a breach,
exactly as ``conditions evaluate`` judges a single reading.
"""

from __future__ import annotations

from typing import Any

from astrovault import reports_common as rp
from astrovault import validation as v
from astrovault.site_thresholds import (
    DEFAULT_MAX_HUMIDITY_PERCENT,
    DEFAULT_MAX_TEMPERATURE_TENTHS,
    DEFAULT_MAX_WIND_TENTHS,
    DEFAULT_MIN_TEMPERATURE_TENTHS,
)
from astrovault.store import Row, Store


def _site_scope(alias: str) -> str:
    """Nullable site filter over a polymorphic asset scope (static alias)."""
    return (
        f"(:site IS NULL OR ({alias}.scope_type = 'site' AND {alias}.scope_code = :site) "  # noqa: S608
        f"OR ({alias}.scope_type = 'telescope' AND {alias}.scope_code IN "
        "(SELECT code FROM telescopes WHERE site_code = :site)) "
        f"OR ({alias}.scope_type = 'instrument' AND {alias}.scope_code IN "
        "(SELECT i.code FROM instruments i JOIN telescopes t "
        "ON t.code = i.telescope_code WHERE t.site_code = :site)))"
    )


_ENGAGED_MINUTES = (
    "COALESCE(SUM(CASE WHEN COALESCE(s.released_at, :as_of_ts) > s.engaged_at "
    "THEN CAST((julianday(COALESCE(s.released_at, :as_of_ts)) "
    "- julianday(s.engaged_at)) * 1440 + 0.5 AS INTEGER) ELSE 0 END), 0)"
)
_THRESHOLDS = "LEFT JOIN site_conditions c ON c.site_code = r.site_code"
_BREACH = {
    "wind_speed_ms": (
        f"r.wind_speed_tenths > COALESCE(c.max_wind_tenths, {DEFAULT_MAX_WIND_TENTHS})"
    ),
    "humidity_percent": (
        f"r.humidity_percent > COALESCE(c.max_humidity_percent, {DEFAULT_MAX_HUMIDITY_PERCENT})"
    ),
    "min_temperature_c": (
        "r.temperature_tenths < COALESCE(c.min_temperature_tenths, "
        f"{DEFAULT_MIN_TEMPERATURE_TENTHS})"
    ),
    "max_temperature_c": (
        "r.temperature_tenths > COALESCE(c.max_temperature_tenths, "
        f"{DEFAULT_MAX_TEMPERATURE_TENTHS})"
    ),
}


def _section(
    store: Store,
    sql: str,
    params: dict[str, object],
    keys: tuple[str, ...],
    fields: tuple[str, ...],
    limit: int,
    offset: int,
) -> Row:
    rows, total = rp.paged_section(
        store, sql, params, order_by=", ".join(keys), limit=limit, offset=offset
    )
    records = [{**{key: row[key] for key in keys}, **rp.int_fields(row, fields)} for row in rows]
    return rp.section(records, total, limit, offset)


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
    as_of_moment = v.parse_datetime(as_of, "as_of") if as_of else v.utc_now()
    params: dict[str, object] = {
        "site": site,
        "as_of_ts": v.format_datetime(as_of_moment),
        **span.params(),
    }
    incident_where = f"WHERE {_site_scope('i')} AND {rp.ts_in_range('i.occurred_at')}"
    sections: dict[str, Row] = {}
    sections["incidents_by_severity_status"] = _section(
        store,
        "SELECT i.severity AS severity, i.status AS status, COUNT(*) AS incidents "  # noqa: S608
        f"FROM incidents i {incident_where} GROUP BY i.severity, i.status",
        params,
        ("severity", "status"),
        ("incidents",),
        limit,
        offset,
    )
    sections["incidents_by_scope"] = _section(
        store,
        "SELECT i.scope_type AS scope_type, i.scope_code AS scope_code, "  # noqa: S608
        "COUNT(*) AS incidents, "
        "COALESCE(SUM(i.status IN ('open', 'investigating')), 0) AS open_incidents, "
        "COALESCE(SUM(i.severity = 'critical'), 0) AS critical_incidents "
        f"FROM incidents i {incident_where} GROUP BY i.scope_type, i.scope_code",
        params,
        ("scope_type", "scope_code"),
        ("incidents", "open_incidents", "critical_incidents"),
        limit,
        offset,
    )
    interlock_where = f"WHERE {_site_scope('s')} AND {rp.ts_in_range('s.engaged_at')}"
    sections["interlocks_by_type_scope"] = _section(
        store,
        "SELECT s.scope_type AS scope_type, s.scope_code AS scope_code, "  # noqa: S608
        "s.interlock_type AS interlock_type, COUNT(*) AS engagements, "
        "COALESCE(SUM(s.status = 'engaged'), 0) AS currently_engaged, "
        f"{_ENGAGED_MINUTES} AS engaged_minutes "
        f"FROM safety_interlocks s {interlock_where} "
        "GROUP BY s.scope_type, s.scope_code, s.interlock_type",
        params,
        ("scope_type", "scope_code", "interlock_type"),
        ("engagements", "currently_engaged", "engaged_minutes"),
        limit,
        offset,
    )
    maintenance_where = f"WHERE {_site_scope('m')} AND {rp.ts_in_range('m.starts_at')}"
    sections["maintenance_by_kind_status"] = _section(
        store,
        "SELECT m.kind AS kind, m.status AS status, COUNT(*) AS windows, "  # noqa: S608
        "COALESCE(SUM(CAST((julianday(m.ends_at) - julianday(m.starts_at)) "
        "* 1440 + 0.5 AS INTEGER)), 0) AS planned_minutes, "
        "COALESCE(SUM(m.blocks_scheduling), 0) AS blocking_windows "
        f"FROM maintenance_windows m {maintenance_where} GROUP BY m.kind, m.status",
        params,
        ("kind", "status"),
        ("windows", "planned_minutes", "blocking_windows"),
        limit,
        offset,
    )
    # One row per site/threshold pair present in range, zero breaches
    # included: the threshold vocabulary is crossed with the readings and
    # each row counts only its own threshold's predicate.
    breach_case = " ".join(
        f"WHEN '{name}' THEN ({predicate})" for name, predicate in _BREACH.items()
    )
    threshold_vocab = " UNION ALL ".join(f"SELECT '{name}' AS threshold" for name in _BREACH)
    sections["breaches_by_site_threshold"] = _section(
        store,
        "SELECT r.site_code AS site_code, t.threshold AS threshold, "  # noqa: S608
        f"COALESCE(SUM(CASE t.threshold {breach_case} ELSE 0 END), 0) AS breaches, "
        "COUNT(*) AS readings "
        f"FROM environmental_readings r {_THRESHOLDS} "
        f"CROSS JOIN ({threshold_vocab}) t "
        "WHERE (:site IS NULL OR r.site_code = :site) AND "
        + rp.ts_in_range("r.recorded_at")
        + " GROUP BY r.site_code, t.threshold",
        params,
        ("site_code", "threshold"),
        ("breaches", "readings"),
        limit,
        offset,
    )
    totals = _totals(store, params, incident_where, interlock_where, maintenance_where)
    filters: dict[str, object] = {
        "site_code": site,
        **span.filters(),
        "as_of": v.format_datetime(as_of_moment),
    }
    return rp.envelope("safety", filters, totals, sections)


def _totals(
    store: Store,
    params: dict[str, object],
    incident_where: str,
    interlock_where: str,
    maintenance_where: str,
) -> dict[str, Any]:
    incidents = store.query_one(
        "SELECT COUNT(*) AS incidents, "  # noqa: S608
        "COALESCE(SUM(i.status IN ('open', 'investigating')), 0) AS open_incidents, "
        "COALESCE(SUM(i.severity = 'critical'), 0) AS critical_incidents "
        f"FROM incidents i {incident_where}",
        params,
    )
    interlocks = store.query_one(
        "SELECT COUNT(*) AS interlock_engagements, "  # noqa: S608
        "COALESCE(SUM(s.status = 'engaged'), 0) AS currently_engaged, "
        f"{_ENGAGED_MINUTES} AS engaged_minutes "
        f"FROM safety_interlocks s {interlock_where}",
        params,
    )
    maintenance = store.query_one(
        "SELECT COUNT(*) AS maintenance_windows, "  # noqa: S608
        "COALESCE(SUM(m.status IN ('planned', 'active')), 0) AS live_windows, "
        "COALESCE(SUM(CAST((julianday(m.ends_at) - julianday(m.starts_at)) "
        "* 1440 + 0.5 AS INTEGER)), 0) AS maintenance_planned_minutes "
        f"FROM maintenance_windows m {maintenance_where}",
        params,
    )
    any_breach = " OR ".join(f"({predicate})" for predicate in _BREACH.values())
    readings = store.query_one(
        "SELECT COUNT(*) AS readings, "
        f"COALESCE(SUM({any_breach}), 0) AS breach_readings, "
        "COALESCE(SUM("
        + " + ".join(f"({predicate})" for predicate in _BREACH.values())
        + "), 0) AS breaches "
        f"FROM environmental_readings r {_THRESHOLDS} "
        "WHERE (:site IS NULL OR r.site_code = :site) AND " + rp.ts_in_range("r.recorded_at"),
        params,
    )
    totals: dict[str, Any] = {}
    for source in (incidents, interlocks, maintenance, readings):
        if source:
            totals.update({key: int(value) for key, value in source.items() if value is not None})
    return totals
