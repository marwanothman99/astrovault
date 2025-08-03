"""Preventive-maintenance intervals and the overdue report.

Kept apart from window CRUD the way archive reports are: the due report
is one set-based query over every live asset, and interval configuration
is the small audited upsert that feeds it.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import safety_common as sc
from astrovault.store import Row, Store
from astrovault.validation_dates import format_datetime, parse_datetime, utc_now
from astrovault.validation_numbers import require_int
from astrovault.validation_text import require_actor

DEFAULT_PREVENTIVE_INTERVAL_DAYS = 180
MAX_INTERVAL_DAYS = 3650


def set_maintenance_interval(
    store: Store, *, actor: str, scope: sc.AssetScope, interval_days: int
) -> Row:
    """Set one asset's preventive-maintenance interval (audited upsert)."""
    actor = require_actor(actor)
    interval_days = require_int(
        interval_days, "interval_days", minimum=1, maximum=MAX_INTERVAL_DAYS
    )
    with store.transaction():
        sc.require_scope_asset(store, scope)
        stamp = rc.now_text()
        store.conn.execute(
            "INSERT INTO asset_maintenance_config"
            "(scope_type, scope_code, interval_days, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?) ON CONFLICT(scope_type, scope_code) "
            "DO UPDATE SET interval_days = excluded.interval_days, "
            "updated_at = excluded.updated_at",
            (scope.scope_type, scope.scope_code, interval_days, stamp, stamp),
        )
        store.audit(
            actor,
            "maintenance.set_interval",
            "maintenance_config",
            scope.key,
            interval_days=interval_days,
        )
        return {
            "scope_type": scope.scope_type,
            "scope_code": scope.scope_code,
            "interval_days": interval_days,
        }


def maintenance_due(
    store: Store, *, as_of: str | None = None, interval_days: int | None = None
) -> dict[str, object]:
    """Assets whose last completed preventive maintenance is overdue.

    One set-based query over every live site, telescope, and instrument:
    an explicit override wins for what-if reports, then the per-asset
    interval config, then the 180-day default. Never-maintained assets are overdue. The report
    is complete either way; the CLI exits 1 while anything is overdue.
    """
    moment = parse_datetime(as_of, "as_of") if as_of else utc_now()
    as_of_text = format_datetime(moment)
    override = (
        require_int(interval_days, "interval_days", minimum=1, maximum=MAX_INTERVAL_DAYS)
        if interval_days is not None
        else None
    )
    rows = store.query(
        "SELECT a.scope_type, a.scope_code, a.name, "
        "COALESCE(:override, c.interval_days, :default_days) AS interval_days, "
        "last.ends_at AS last_preventive_ends_at, "
        "CASE WHEN last.ends_at IS NULL THEN NULL "
        "ELSE CAST(julianday(:as_of) - julianday(last.ends_at) AS INTEGER) END AS days_since, "
        "CASE WHEN last.ends_at IS NULL THEN NULL "
        "ELSE date(last.ends_at, '+' || "
        "COALESCE(:override, c.interval_days, :default_days) || ' days') END AS due_on "
        "FROM (SELECT 'site' AS scope_type, code AS scope_code, name FROM sites "
        "WHERE status != 'decommissioned' "
        "UNION ALL "
        "SELECT 'telescope', code, name FROM telescopes "
        "WHERE status != 'decommissioned' "
        "UNION ALL "
        "SELECT 'instrument', code, name FROM instruments "
        "WHERE status != 'retired') a "
        "LEFT JOIN asset_maintenance_config c "
        "ON c.scope_type = a.scope_type AND c.scope_code = a.scope_code "
        "LEFT JOIN (SELECT scope_type, scope_code, MAX(ends_at) AS ends_at "
        "FROM maintenance_windows WHERE kind = 'preventive' AND status = 'completed' "
        "GROUP BY scope_type, scope_code) last "
        "ON last.scope_type = a.scope_type AND last.scope_code = a.scope_code "
        "WHERE last.ends_at IS NULL "
        "OR julianday(:as_of) - julianday(last.ends_at) > "
        "COALESCE(:override, c.interval_days, :default_days) "
        "ORDER BY (last.ends_at IS NOT NULL), days_since DESC, a.scope_type, a.scope_code",
        {
            "override": override,
            "default_days": DEFAULT_PREVENTIVE_INTERVAL_DAYS,
            "as_of": as_of_text,
        },
    )
    checked = store.query_one(
        "SELECT COUNT(*) AS n FROM ("
        "SELECT code FROM sites WHERE status != 'decommissioned' "
        "UNION ALL SELECT code FROM telescopes WHERE status != 'decommissioned' "
        "UNION ALL SELECT code FROM instruments WHERE status != 'retired')"
    )
    return {
        "as_of": as_of_text,
        "default_interval_days": DEFAULT_PREVENTIVE_INTERVAL_DAYS,
        "checked_assets": int(checked["n"]) if checked else 0,
        "overdue_count": len(rows),
        "overdue": rows,
    }
