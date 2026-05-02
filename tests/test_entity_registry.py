"""Guard tests for the single declared entity-count registry.

Every schema table is either counted through the registry's
literal mappings or excluded with a stated reason; health and
metrics read the same declaration, so their labels and queries
are checked against the live schema here rather than trusted.
"""

from astrovault.entity_registry import (
    COUNT_SQL,
    EXCLUDED_TABLES,
    STATUS_SQL,
    health_counts,
    status_counts,
)
from astrovault.health import health
from astrovault.metrics import metrics
from astrovault.store import Store
from tests.conftest import make_site


def _schema_tables(store: Store) -> set[str]:
    rows = store.query(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    )
    return {str(row["name"]) for row in rows}


def _counted_table(sql: str) -> str:
    prefix = "SELECT COUNT(*) AS n FROM "
    assert sql.startswith(prefix), sql
    return sql.removeprefix(prefix)


def _status_table(sql: str) -> str:
    prefix = "SELECT status, COUNT(*) AS n FROM "
    suffix = " GROUP BY status"
    assert sql.startswith(prefix) and sql.endswith(suffix), sql
    return sql.removeprefix(prefix).removesuffix(suffix)


def test_every_schema_table_is_counted_or_excluded_with_reason(store: Store) -> None:
    counted = {_counted_table(sql) for sql in COUNT_SQL.values()}
    assert len(counted) == len(COUNT_SQL)
    assert counted.isdisjoint(EXCLUDED_TABLES)
    assert counted | set(EXCLUDED_TABLES) == _schema_tables(store)
    assert all(reason.strip() for reason in EXCLUDED_TABLES.values())


def test_status_mapping_counts_only_counted_tables(store: Store) -> None:
    counted = {_counted_table(sql) for sql in COUNT_SQL.values()}
    status_tables = {_status_table(sql) for sql in STATUS_SQL.values()}
    assert len(status_tables) == len(STATUS_SQL)
    assert status_tables <= counted


def test_health_and_metrics_read_the_same_registry(store: Store) -> None:
    make_site(store)
    counts = health_counts(store)
    assert counts["sites"] == 1
    assert set(counts) == set(COUNT_SQL)
    by_status = status_counts(store)
    assert by_status["site"] == {"active": 1}
    assert set(by_status) == set(STATUS_SQL)
    report = health(store)
    assert report["counts"] == counts
    summary = metrics(store)
    assert summary["by_status"] == by_status
    totals = summary["totals"]
    assert isinstance(totals, dict)
    assert totals["site"] == counts["sites"]
