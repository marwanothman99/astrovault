"""Operational metrics: record counts by status for the main entities.

One set-based ``UNION ALL`` query with ``GROUP BY status`` per entity; no
table is loaded into Python and no query runs per row. Entity names in the
result are the operator-facing singular nouns used by the audit trail.
"""

from __future__ import annotations

from astrovault.safety_common import safety_counts
from astrovault.store import Store

# (entity label, table, health count label) — static identifiers only,
# never user input. Health imports this registry instead of restating it.
ENTITIES = (
    ("site", "sites", "sites"),
    ("telescope", "telescopes", "telescopes"),
    ("instrument", "instruments", "instruments"),
    ("institution", "institutions", "institutions"),
    ("investigator", "investigators", "investigators"),
    ("cycle", "observing_cycles", "cycles"),
    ("proposal", "proposals", "proposals"),
    ("allocation", "allocations", "allocations"),
    ("target", "targets", "targets"),
    ("run", "observing_runs", "runs"),
    ("calibration_plan", "calibration_plans", "calibration_plans"),
    ("calibration_frame", "calibration_frames", "calibration_frames"),
    ("exposure", "exposures", "exposures"),
    ("product", "data_products", "products"),
    ("archive_location", "archive_locations", "archive_locations"),
    ("maintenance_window", "maintenance_windows", "maintenance_windows"),
    ("safety_interlock", "safety_interlocks", "safety_interlocks"),
    ("incident", "incidents", "incidents"),
    ("visitor_program", "visitor_programs", "visitor_programs"),
    ("booking", "bookings", "bookings"),
    ("invoice", "invoices", "invoices"),
    ("actor", "actors", "actors"),
    ("staff_member", "staff_members", "staff_members"),
    ("shift", "shifts", "shifts"),
    ("swap_request", "swap_requests", "swap_requests"),
    ("handover", "handovers", "handovers"),
    ("instrument_config", "instrument_configs", "instrument_configs"),
    ("pipeline_job", "pipeline_jobs", "pipeline_jobs"),
    ("notification", "notifications", "notifications"),
)


def billing_counts(store: Store) -> dict[str, int]:
    """Headline visitor/billing figures, one set-based query.

    Shared by metrics and health, like ``safety_counts``: open programs
    (open or full), cents still outstanding on issued invoices, invoices
    overdue as of today (derived, never stored), and total credit minutes
    held across institution accounts.
    """
    row = store.query_one(
        "SELECT "
        "(SELECT COUNT(*) FROM visitor_programs WHERE status IN ('open', 'full')) "
        "AS open_programs, "
        "(SELECT COALESCE(SUM(i.total_cents - COALESCE(p.paid_cents, 0)), 0) "
        "FROM invoices i LEFT JOIN (SELECT invoice_code, SUM(amount_cents) AS paid_cents "
        "FROM invoice_payments GROUP BY invoice_code) p ON p.invoice_code = i.code "
        "WHERE i.status = 'issued') AS outstanding_invoice_cents, "
        "(SELECT COUNT(*) FROM invoices i "
        "LEFT JOIN (SELECT invoice_code, SUM(amount_cents) AS paid_cents "
        "FROM invoice_payments GROUP BY invoice_code) p ON p.invoice_code = i.code "
        "WHERE i.status = 'issued' AND i.due_on < date('now') "
        "AND i.total_cents > COALESCE(p.paid_cents, 0)) AS overdue_invoices, "
        "(SELECT COALESCE(SUM(balance_minutes), 0) FROM credit_accounts) "
        "AS credit_minutes_total"
    )
    keys = (
        "open_programs",
        "outstanding_invoice_cents",
        "overdue_invoices",
        "credit_minutes_total",
    )
    return {key: int(row[key]) if row else 0 for key in keys}


def staffing_counts(store: Store) -> dict[str, int]:
    """Headline staffing figures, one set-based query.

    Shared by metrics and health, like ``safety_counts``: shifts currently
    active, handovers still open, swaps awaiting a decision, staff on
    call right now, and sites understaffed today (UTC) against their
    configured minimums — the same distinct-staff, live-status counting
    as the coverage report, evaluated for the current date in SQL.
    """
    row = store.query_one(
        "SELECT "
        "(SELECT COUNT(*) FROM shifts WHERE status = 'active') AS active_shifts, "
        "(SELECT COUNT(*) FROM handovers WHERE status = 'open') AS open_handovers, "
        "(SELECT COUNT(*) FROM swap_requests WHERE status = 'pending') AS pending_swaps, "
        "(SELECT COUNT(DISTINCT staff_code) FROM shifts WHERE shift_kind = 'on-call' "
        "AND status IN ('scheduled', 'active') "
        "AND starts_at <= strftime('%Y-%m-%dT%H:%M:%SZ', 'now') "
        "AND ends_at > strftime('%Y-%m-%dT%H:%M:%SZ', 'now')) AS on_call_now, "
        "(SELECT COUNT(DISTINCT r.site_code) FROM site_staffing_requirements r "
        "WHERE r.min_staff > (SELECT COUNT(DISTINCT s.staff_code) FROM shifts s "
        "WHERE s.site_code = r.site_code AND s.shift_kind = r.shift_kind "
        "AND s.status IN ('scheduled', 'active', 'completed') "
        "AND s.starts_at < date('now', '+1 day') || 'T00:00:00Z' "
        "AND s.ends_at > date('now') || 'T00:00:00Z')) AS understaffed_sites_today"
    )
    keys = (
        "active_shifts",
        "open_handovers",
        "pending_swaps",
        "on_call_now",
        "understaffed_sites_today",
    )
    return {key: int(row[key]) if row else 0 for key in keys}


def pipeline_counts(store: Store) -> dict[str, int]:
    """Headline pipeline/outbox figures, one set-based query.

    Shared by metrics and health, like ``staffing_counts``: jobs queued,
    running, and failed, queued jobs blocked on unfinished dependencies,
    notifications pending/failed/suppressed, and active configs.
    """
    row = store.query_one(
        "SELECT "
        "(SELECT COUNT(*) FROM pipeline_jobs WHERE status = 'queued') "
        "AS queued_jobs, "
        "(SELECT COUNT(*) FROM pipeline_jobs WHERE status = 'running') "
        "AS running_jobs, "
        "(SELECT COUNT(*) FROM pipeline_jobs WHERE status = 'failed') "
        "AS failed_jobs, "
        "(SELECT COUNT(DISTINCT j.code) FROM pipeline_jobs j "
        "JOIN job_dependencies d ON d.job_code = j.code "
        "JOIN pipeline_jobs dep ON dep.code = d.depends_on_code "
        "WHERE j.status = 'queued' AND dep.status != 'succeeded') "
        "AS blocked_jobs, "
        "(SELECT COUNT(*) FROM notifications WHERE status = 'pending') "
        "AS pending_notifications, "
        "(SELECT COUNT(*) FROM notifications WHERE status = 'failed') "
        "AS failed_notifications, "
        "(SELECT COUNT(*) FROM notifications WHERE status = 'suppressed') "
        "AS suppressed_notifications, "
        "(SELECT COUNT(*) FROM instrument_configs WHERE status = 'active') "
        "AS active_configs"
    )
    keys = (
        "queued_jobs",
        "running_jobs",
        "failed_jobs",
        "blocked_jobs",
        "pending_notifications",
        "failed_notifications",
        "suppressed_notifications",
        "active_configs",
    )
    return {key: int(row[key]) if row else 0 for key in keys}


def metrics(store: Store) -> dict[str, object]:
    union = " UNION ALL ".join(
        f"SELECT '{label}' AS entity, status, COUNT(*) AS n FROM {table} GROUP BY status"  # noqa: S608
        for label, table, _count in ENTITIES
    )
    by_status: dict[str, dict[str, int]] = {label: {} for label, _t, _c in ENTITIES}
    for row in store.query(union):
        by_status[str(row["entity"])][str(row["status"])] = int(row["n"])
    totals = store.query_one(
        "SELECT (SELECT COUNT(*) FROM reviews) AS reviews, "
        "(SELECT COUNT(*) FROM audit_log) AS audit_entries, "
        "(SELECT COALESCE(SUM(used_bytes), 0) FROM archive_locations) AS archive_used_bytes, "
        "(SELECT COALESCE(SUM(capacity_bytes), 0) FROM archive_locations) "
        "AS archive_capacity_bytes"
    )
    return {
        "by_status": by_status,
        "totals": {label: sum(counts.values()) for label, counts in by_status.items()},
        "reviews": int(totals["reviews"]) if totals else 0,
        "audit_entries": int(totals["audit_entries"]) if totals else 0,
        "archive_used_bytes": int(totals["archive_used_bytes"]) if totals else 0,
        "archive_capacity_bytes": int(totals["archive_capacity_bytes"]) if totals else 0,
        "safety": safety_counts(store),
        "billing": billing_counts(store),
        "staffing": staffing_counts(store),
        "pipeline": pipeline_counts(store),
    }
