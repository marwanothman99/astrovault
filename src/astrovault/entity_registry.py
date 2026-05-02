"""The single declared entity-count registry behind health and metrics.

Every table is declared exactly once: either as an
:class:`~astrovault.entity_counts_core.EntityCount` entry carrying
its health label, its literal count query, and -- for
status-bearing entities -- its metrics label and literal
by-status query, or in :data:`EXCLUDED_TABLES` with the reason
its count is not an operator-facing quantity. Health reads the
count queries, metrics reads the by-status queries, and the
guard tests compare the declaration against the live schema,
so the two surfaces cannot drift and a new table counted
nowhere fails the suite instead of silently vanishing from
the health page. Entries live in three data segments
(``entity_counts_core``/``_ops``/``_science``) purely so no
module grows past the size ceiling; the registry is the
assembly here, in health-report order.
"""

from __future__ import annotations

from astrovault.entity_counts_core import CORE_ENTITY_COUNTS, EntityCount
from astrovault.entity_counts_ops import OPS_ENTITY_COUNTS
from astrovault.entity_counts_science import SCIENCE_ENTITY_COUNTS
from astrovault.store import Store

__all__ = [
    "ENTITY_COUNTS",
    "EXCLUDED_TABLES",
    "EntityCount",
    "health_counts",
    "status_counts",
]

ENTITY_COUNTS: tuple[EntityCount, ...] = (
    *CORE_ENTITY_COUNTS,
    *OPS_ENTITY_COUNTS,
    *SCIENCE_ENTITY_COUNTS,
)

# Tables deliberately not health-counted, each with its reason. A
# table joins this mapping only when its count is reported
# elsewhere or is not an operator-facing quantity at all.
EXCLUDED_TABLES: dict[str, str] = {
    "asset_maintenance_config": "per-asset configuration rows, counted through their assets",
    "audit_log": "append-only ledger, reported as audit_entries in metrics totals",
    "proposal_co_investigators": "link rows, counted through proposals and investigators",
    "run_targets": "link rows, counted through observing runs and targets",
    "schema_migrations": "internal version ledger, reported as schema_version",
    "site_conditions": "per-site threshold configuration, counted through sites",
    "site_staffing_requirements": "per-site staffing configuration, counted through sites",
}


def health_counts(store: Store) -> dict[str, int]:
    """Row count per health label, one literal query per entry."""
    counts: dict[str, int] = {}
    for entry in ENTITY_COUNTS:
        row = store.query_one(entry.count_sql)
        counts[entry.health_label] = int(row["n"]) if row is not None else 0
    return counts


def status_counts(store: Store) -> dict[str, dict[str, int]]:
    """Counts by status per metrics label, status-bearing entries only."""
    by_status: dict[str, dict[str, int]] = {}
    for entry in ENTITY_COUNTS:
        if entry.status_label is None or entry.status_sql is None:
            continue
        by_status[entry.status_label] = {
            str(row["status"]): int(row["n"]) for row in store.query(entry.status_sql)
        }
    return by_status
