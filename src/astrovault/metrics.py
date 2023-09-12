"""Operational metrics: record counts by status for the main entities.

One set-based ``UNION ALL`` query with ``GROUP BY status`` per entity; no
table is loaded into Python and no query runs per row. Entity names in the
result are the operator-facing singular nouns used by the audit trail.
"""

from __future__ import annotations

from astrovault.store import Store

# (entity label, table) — static identifiers only, never user input.
_ENTITIES = (
    ("site", "sites"),
    ("telescope", "telescopes"),
    ("instrument", "instruments"),
    ("institution", "institutions"),
    ("investigator", "investigators"),
    ("cycle", "observing_cycles"),
    ("proposal", "proposals"),
    ("allocation", "allocations"),
    ("target", "targets"),
    ("run", "observing_runs"),
    ("calibration_plan", "calibration_plans"),
    ("calibration_frame", "calibration_frames"),
    ("exposure", "exposures"),
    ("product", "data_products"),
    ("archive_location", "archive_locations"),
)


def metrics(store: Store) -> dict[str, object]:
    union = " UNION ALL ".join(
        f"SELECT '{label}' AS entity, status, COUNT(*) AS n FROM {table} GROUP BY status"  # noqa: S608
        for label, table in _ENTITIES
    )
    by_status: dict[str, dict[str, int]] = {label: {} for label, _ in _ENTITIES}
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
    }
