"""Preventive-maintenance intervals and the overdue report.

Kept apart from window CRUD the way archive reports are: the due report
is one set-based query over every live asset, and interval configuration
is the small audited upsert that feeds it.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import safety_common as sc
from astrovault import validation as v
from astrovault.store import Row, Store

DEFAULT_PREVENTIVE_INTERVAL_DAYS = 180
MAX_INTERVAL_DAYS = 3650


def set_maintenance_interval(
    store: Store, *, actor: str, scope_type: str, scope_code: str, interval_days: int
) -> Row:
    """Set one asset's preventive-maintenance interval (audited upsert)."""
    actor = v.require_actor(actor)
    scope_type, scope_code = sc.parse_scope(scope_type, scope_code)
    interval_days = v.require_int(
        interval_days, "interval_days", minimum=1, maximum=MAX_INTERVAL_DAYS
    )
    with store.transaction():
        sc.require_scope_asset(store, scope_type, scope_code)
        stamp = rc.now_text()
        store.conn.execute(
            "INSERT INTO asset_maintenance_config"
            "(scope_type, scope_code, interval_days, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?) ON CONFLICT(scope_type, scope_code) "
            "DO UPDATE SET interval_days = excluded.interval_days, "
            "updated_at = excluded.updated_at",
            (scope_type, scope_code, interval_days, stamp, stamp),
        )
        store.audit(
            actor,
            "maintenance.set_interval",
            "maintenance_config",
            f"{scope_type}:{scope_code}",
            {"interval_days": interval_days},
        )
        return {
            "scope_type": scope_type,
            "scope_code": scope_code,
            "interval_days": interval_days,
        }


_DUE_ASSETS_SQL = """
    SELECT 'site' AS scope_type, code AS scope_code, name FROM sites
        WHERE status != 'decommissioned'
    UNION ALL
    SELECT 'telescope', code, name FROM telescopes WHERE status != 'decommissioned'
    UNION ALL
    SELECT 'instrument', code, name FROM instruments WHERE status != 'retired'
"""


def maintenance_due(
    store: Store, *, as_of: str | None = None, interval_days: int | None = None
) -> dict[str, object]:
    """Assets whose last completed preventive maintenance is overdue.

    One set-based query over every live site, telescope, and instrument:
    an explicit override wins for what-if reports, then the per-asset
    interval config, then the 180-day default. Never-maintained assets are overdue. The report
    is complete either way; the CLI exits 1 while anything is overdue.
    """
    moment = v.parse_datetime(as_of, "as_of") if as_of else v.utc_now()
    as_of_text = v.format_datetime(moment)
    override = (
        v.require_int(interval_days, "interval_days", minimum=1, maximum=MAX_INTERVAL_DAYS)
        if interval_days is not None
        else None
    )
    rows = store.query(
        "SELECT a.scope_type, a.scope_code, a.name, "  # noqa: S608 - static asset union
        "COALESCE(:override, c.interval_days, :default_days) AS interval_days, "
        "last.ends_at AS last_preventive_ends_at, "
        "CASE WHEN last.ends_at IS NULL THEN NULL "
        "ELSE CAST(julianday(:as_of) - julianday(last.ends_at) AS INTEGER) END AS days_since, "
        "CASE WHEN last.ends_at IS NULL THEN NULL "
        "ELSE date(last.ends_at, '+' || "
        "COALESCE(:override, c.interval_days, :default_days) || ' days') END AS due_on "
        f"FROM ({_DUE_ASSETS_SQL}) a "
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
    checked = store.query_one(f"SELECT COUNT(*) AS n FROM ({_DUE_ASSETS_SQL})")  # noqa: S608
    return {
        "as_of": as_of_text,
        "default_interval_days": DEFAULT_PREVENTIVE_INTERVAL_DAYS,
        "checked_assets": int(checked["n"]) if checked else 0,
        "overdue_count": len(rows),
        "overdue": rows,
    }
