"""Archive report: product holdings, embargo state, and growth.

The date range bounds product creation; ``--as-of`` (default today, UTC)
is the date embargo state is judged at, with the same rule as
``archive embargo``: a non-withdrawn product is embargoed while
``proprietary_until >= as_of`` and public once that date has passed (or
was never set); withdrawn products are counted separately either way.
Location capacity/used bytes are current location state, not
date-bounded; the product counts beside them are in-range products
archived there. Growth buckets are creation months (``YYYY-MM``) with
running cumulative counts computed in SQL.
"""

from __future__ import annotations

from typing import Any

from astrovault import reports_common as rp
from astrovault import validation as v
from astrovault.store import Row, Store

_FIELDS = (
    "products",
    "bytes",
    "public_count",
    "public_bytes",
    "embargoed_count",
    "embargoed_bytes",
    "withdrawn_count",
    "withdrawn_bytes",
    "archived_count",
    "archived_bytes",
)

_AGGREGATES = (
    "COUNT(*) AS products, COALESCE(SUM(p.size_bytes), 0) AS bytes, "
    "COALESCE(SUM(p.status != 'withdrawn' AND (p.proprietary_until IS NULL "
    "OR p.proprietary_until < :as_of)), 0) AS public_count, "
    "COALESCE(SUM(CASE WHEN p.status != 'withdrawn' AND "
    "(p.proprietary_until IS NULL OR p.proprietary_until < :as_of) "
    "THEN p.size_bytes ELSE 0 END), 0) AS public_bytes, "
    "COALESCE(SUM(p.status != 'withdrawn' AND p.proprietary_until >= :as_of), 0) "
    "AS embargoed_count, "
    "COALESCE(SUM(CASE WHEN p.status != 'withdrawn' "
    "AND p.proprietary_until >= :as_of THEN p.size_bytes ELSE 0 END), 0) "
    "AS embargoed_bytes, "
    "COALESCE(SUM(p.status = 'withdrawn'), 0) AS withdrawn_count, "
    "COALESCE(SUM(CASE WHEN p.status = 'withdrawn' THEN p.size_bytes "
    "ELSE 0 END), 0) AS withdrawn_bytes, "
    "COALESCE(SUM(p.status = 'archived'), 0) AS archived_count, "
    "COALESCE(SUM(CASE WHEN p.status = 'archived' THEN p.size_bytes "
    "ELSE 0 END), 0) AS archived_bytes"
)

_WHERE = "WHERE " + rp.ts_in_range("p.created_at")


def embargo_counts(store: Store, *, on_date: str) -> dict[str, int]:
    """Public/embargoed/withdrawn counts and bytes as of a date.

    Shared with ``archive embargo`` so the two surfaces cannot disagree
    about what embargoed means.
    """
    on = v.parse_date(on_date, "on_date").isoformat()
    row = store.query_one(
        f"SELECT {_AGGREGATES} FROM data_products p",  # noqa: S608
        {"as_of": on, "from_ts": None, "to_ts": None},
    )
    counts = rp.int_fields(row, _FIELDS)
    return {
        "public_count": counts["public_count"],
        "embargoed_count": counts["embargoed_count"],
        "withdrawn_count": counts["withdrawn_count"],
        "public_bytes": counts["public_bytes"],
        "embargoed_bytes": counts["embargoed_bytes"],
        "total_count": counts["products"],
    }


def _grouped(
    store: Store, params: dict[str, object], key: str, expression: str, limit: int, offset: int
) -> Row:
    rows, total = rp.paged_section(
        store,
        f"SELECT {expression} AS {key}, {_AGGREGATES} "  # noqa: S608
        f"FROM data_products p {_WHERE} GROUP BY {expression}",
        params,
        order_by=key,
        limit=limit,
        offset=offset,
    )
    records = [{key: row[key], **rp.int_fields(row, _FIELDS)} for row in rows]
    return rp.section(records, total, limit, offset)


def _by_location(store: Store, params: dict[str, object], limit: int, offset: int) -> Row:
    """Every location (even empty) plus an ``unassigned`` row when needed."""
    sql = (
        "SELECT keys.location_code AS location_code, l.medium AS medium, "  # noqa: S608
        "l.status AS location_status, l.capacity_bytes AS capacity_bytes, "
        "l.used_bytes AS used_bytes, "
        "COUNT(p.code) AS products, COALESCE(SUM(p.size_bytes), 0) AS bytes "
        "FROM (SELECT code AS location_code FROM archive_locations "
        "UNION SELECT 'unassigned' WHERE EXISTS ("
        "SELECT 1 FROM data_products p WHERE p.archive_location_code IS NULL AND "
        + rp.ts_in_range("p.created_at")
        + ")) keys "
        "LEFT JOIN archive_locations l ON l.code = keys.location_code "
        "LEFT JOIN data_products p ON (p.archive_location_code = keys.location_code "
        "OR (keys.location_code = 'unassigned' AND p.archive_location_code IS NULL)) AND "
        + rp.ts_in_range("p.created_at")
        + " GROUP BY keys.location_code, l.medium, l.status, "
        "l.capacity_bytes, l.used_bytes"
    )
    rows, total = rp.paged_section(
        store, sql, params, order_by="location_code", limit=limit, offset=offset
    )
    records: list[dict[str, Any]] = []
    for row in rows:
        record: dict[str, Any] = {
            "location_code": row["location_code"],
            "medium": row["medium"],
            "location_status": row["location_status"],
        }
        record.update(rp.int_fields(row, ("capacity_bytes", "used_bytes", "products", "bytes")))
        if row["location_code"] == "unassigned":
            record["capacity_bytes"] = None
            record["used_bytes"] = None
        records.append(record)
    return rp.section(records, total, limit, offset)


def _growth(store: Store, params: dict[str, object], limit: int, offset: int) -> Row:
    rows, total = rp.paged_section(
        store,
        "SELECT month, products, bytes, "  # noqa: S608
        "SUM(products) OVER (ORDER BY month) AS cumulative_products, "
        "SUM(bytes) OVER (ORDER BY month) AS cumulative_bytes FROM ("
        "SELECT substr(p.created_at, 1, 7) AS month, COUNT(*) AS products, "
        f"COALESCE(SUM(p.size_bytes), 0) AS bytes FROM data_products p {_WHERE} "
        "GROUP BY month)",
        params,
        order_by="month",
        limit=limit,
        offset=offset,
    )
    records = [
        {
            "month": row["month"],
            **rp.int_fields(row, ("products", "bytes", "cumulative_products", "cumulative_bytes")),
        }
        for row in rows
    ]
    return rp.section(records, total, limit, offset)


def archive_report(
    store: Store,
    *,
    from_date: str | None = None,
    to_date: str | None = None,
    as_of: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, object]:
    """Holdings by type/status/location, embargo state, growth (module doc)."""
    span = rp.parse_range(from_date, to_date)
    as_of_date = (
        v.parse_date(as_of, "as_of").isoformat() if as_of else v.utc_now().date().isoformat()
    )
    params: dict[str, object] = {"as_of": as_of_date, **span.params()}
    totals_row = store.query_one(
        f"SELECT {_AGGREGATES} FROM data_products p {_WHERE}",  # noqa: S608
        params,
    )
    totals: dict[str, Any] = rp.int_fields(totals_row, _FIELDS)
    locations = store.query_one(
        "SELECT COUNT(*) AS locations, "
        "COALESCE(SUM(capacity_bytes), 0) AS capacity_bytes, "
        "COALESCE(SUM(used_bytes), 0) AS used_bytes FROM archive_locations"
    )
    totals.update(rp.int_fields(locations, ("locations", "capacity_bytes", "used_bytes")))
    sections = {
        "by_type": _grouped(store, params, "product_type", "p.product_type", limit, offset),
        "by_status": _grouped(store, params, "status", "p.status", limit, offset),
        "by_location": _by_location(store, params, limit, offset),
        "growth_by_month": _growth(store, params, limit, offset),
    }
    filters: dict[str, object] = {**span.filters(), "as_of": as_of_date}
    return rp.envelope("archive", filters, totals, sections)
