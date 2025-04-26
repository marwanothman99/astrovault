"""Shared shapes for facility systems and their readings.

Power, cooling, and network readings all follow one pattern: validate
the parent system inside the write transaction, refuse readings for a
decommissioned system, refuse a second reading at the same instant
(two values for one moment cannot both be the record), insert, and
audit. That shape lives here once; each subsystem states its table,
parent, and values. Timestamps are minute-aligned UTC text, so stored
values compare exactly as text and as instants.
"""

from __future__ import annotations

from collections.abc import Mapping

from astrovault import registry_common as rc
from astrovault.errors import conflict, state
from astrovault.store import Row, Store
from astrovault.validation_dates import (
    DateRange,
    format_datetime,
    parse_datetime,
    parse_range,
    require_minute_aligned,
)


def parse_at(value: str, field: str) -> str:
    """One minute-aligned UTC instant as stored text."""
    return format_datetime(require_minute_aligned(parse_datetime(value, field), field))


def optional_at(value: str | None, field: str = "at") -> str | None:
    """An optional report instant; None means unbounded/latest."""
    return parse_at(value, field) if value else None


def report_range(from_date: str | None, to_date: str | None) -> DateRange:
    """Inclusive report date range; reversed bounds are refused."""
    return parse_range(from_date, to_date)


def require_live_system(row: Row, label: str, action: str) -> None:
    """Refuse readings/events for a decommissioned facility system."""
    if row["status"] == "decommissioned":
        raise state(
            f"{label}_decommissioned",
            f"{label} {row['code']} is decommissioned; {action} is refused",
        )


def record_reading(
    store: Store,
    *,
    actor: str,
    table: str,
    label: str,
    parent_table: str,
    parent_label: str,
    parent_column: str,
    parent_code: str,
    at_column: str,
    at: str,
    values: Mapping[str, object],
    audit_action: str,
) -> Row:
    """Insert one reading/check row for a live parent, audited.

    The parent is re-read inside the write transaction, so a system
    decommissioned concurrently cannot accept a reading, and the
    duplicate-instant check reads under the same write lock (the
    UNIQUE constraint is the backstop).
    """
    with store.transaction():
        parent = store.fetch(parent_table, parent_code, parent_label)
        require_live_system(parent, parent_label, "recording a reading")
        duplicate = store.query_one(
            f"SELECT id FROM {table} WHERE {parent_column} = ? AND {at_column} = ?",  # noqa: S608
            (parent_code, at),
        )
        if duplicate is not None:
            raise conflict(
                f"{label}_exists",
                f"{parent_label} {parent_code} already has a {label} at {at}",
            )
        row_id = rc.insert_row(store, table, {parent_column: parent_code, at_column: at, **values})
        store.audit_action(
            actor, audit_action, str(row_id), **{parent_column: parent_code, at_column: at}
        )
        row = store.query_one(f"SELECT * FROM {table} WHERE id = ?", (row_id,))  # noqa: S608
        assert row is not None  # noqa: S101 - just inserted in this transaction
        return row


def latest_child_sql(table: str, parent_column: str, at_column: str) -> str:
    """SQL fragment: each parent's newest child row at or before ``:at``.

    Bind ``at`` (NULL for the newest overall). The window ranks within
    each parent, so callers join once instead of querying per system.
    Table/column names are internal constants, never caller input.
    """
    return (
        f"SELECT *, ROW_NUMBER() OVER (PARTITION BY {parent_column} "  # noqa: S608
        f"ORDER BY {at_column} DESC, id DESC) AS rank FROM {table} "
        f"WHERE (:at IS NULL OR {at_column} <= :at)"
    )
