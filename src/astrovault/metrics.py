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
)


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
    }
