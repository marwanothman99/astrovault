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
    }
