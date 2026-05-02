"""Guard tests for the single declared entity-count registry.

Every schema table is either counted through one registry entry
or excluded with a stated reason; health and metrics read the
same declaration, so their labels and literal queries are
checked against the live schema here rather than trusted.
"""

from astrovault.entity_registry import ENTITY_COUNTS, EXCLUDED_TABLES, health_counts, status_counts
from astrovault.health import health
from astrovault.metrics import metrics
from astrovault.store import Store
from tests.conftest import make_site


def _schema_tables(store: Store) -> set[str]:
    rows = store.query(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    )
    return {str(row["name"]) for row in rows}


def test_every_schema_table_is_counted_or_excluded_with_reason(store: Store) -> None:
    counted = {entry.table for entry in ENTITY_COUNTS}
    assert counted.isdisjoint(EXCLUDED_TABLES)
    assert counted | set(EXCLUDED_TABLES) == _schema_tables(store)
    assert all(reason.strip() for reason in EXCLUDED_TABLES.values())


def test_registry_labels_are_unique(store: Store) -> None:
    health_labels = [entry.health_label for entry in ENTITY_COUNTS]
    status_labels = [entry.status_label for entry in ENTITY_COUNTS if entry.status_label]
    tables = [entry.table for entry in ENTITY_COUNTS]
    assert len(set(health_labels)) == len(health_labels)
    assert len(set(status_labels)) == len(status_labels)
    assert len(set(tables)) == len(tables)


def test_registry_literal_queries_name_their_table(store: Store) -> None:
    for entry in ENTITY_COUNTS:
        prefix = "SELECT COUNT(*) AS n FROM "
        assert entry.count_sql == prefix + entry.table
        if entry.status_label is None:
            assert entry.status_sql is None
        else:
            status_prefix = "SELECT status, COUNT(*) AS n FROM "
            assert entry.status_sql == status_prefix + entry.table + " GROUP BY status"


def test_health_and_metrics_read_the_same_registry(store: Store) -> None:
    make_site(store)
    counts = health_counts(store)
    assert counts["sites"] == 1
    assert set(counts) == {entry.health_label for entry in ENTITY_COUNTS}
    by_status = status_counts(store)
    assert by_status["site"] == {"active": 1}
    assert set(by_status) == {
        entry.status_label for entry in ENTITY_COUNTS if entry.status_label is not None
    }
    report = health(store)
    assert report["counts"] == counts
    summary = metrics(store)
    assert summary["by_status"] == by_status
    totals = summary["totals"]
    assert isinstance(totals, dict)
    assert totals["site"] == counts["sites"]
