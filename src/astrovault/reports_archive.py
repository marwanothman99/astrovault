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

Holdings totals and the by-type/by-status sections come from one
literal dimension-union statement: each product contributes one row
per dimension, with its embargo indicators computed once in the
population CTE, and a single aggregate groups them. No SQL is
assembled from fragments.
"""

from __future__ import annotations

from typing import Any

from astrovault import reports_common as rp
from astrovault.store import Row, Store
from astrovault.validation_dates import parse_date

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


def _holdings(store: Store, params: dict[str, object]) -> list[Row]:
    """Totals/by-type/by-status holdings in one dimension-union query."""
    return store.query(
        """
        WITH population AS (
          SELECT p.product_type AS product_type, p.status AS status,
                 p.size_bytes AS size_bytes,
                 (p.status != 'withdrawn'
                  AND (p.proprietary_until IS NULL
                       OR p.proprietary_until < :as_of)) AS is_public,
                 (p.status != 'withdrawn'
                  AND p.proprietary_until >= :as_of) AS is_embargoed,
                 (p.status = 'withdrawn') AS is_withdrawn,
                 (p.status = 'archived') AS is_archived
          FROM data_products p
          WHERE (:from_ts IS NULL OR p.created_at >= :from_ts)
            AND (:to_ts IS NULL OR p.created_at < :to_ts)
        ),
        dimension_rows AS (
          SELECT 'total' AS dimension, '' AS dimension_key, size_bytes,
                 is_public, is_embargoed, is_withdrawn, is_archived
          FROM population
          UNION ALL
          SELECT 'by_type', product_type, size_bytes,
                 is_public, is_embargoed, is_withdrawn, is_archived
          FROM population
          UNION ALL
          SELECT 'by_status', status, size_bytes,
                 is_public, is_embargoed, is_withdrawn, is_archived
          FROM population
        )
        SELECT dimension, dimension_key,
               COUNT(*) AS products,
               COALESCE(SUM(size_bytes), 0) AS bytes,
               COALESCE(SUM(is_public), 0) AS public_count,
               COALESCE(SUM(CASE WHEN is_public THEN size_bytes ELSE 0 END), 0)
                 AS public_bytes,
               COALESCE(SUM(is_embargoed), 0) AS embargoed_count,
               COALESCE(SUM(CASE WHEN is_embargoed THEN size_bytes ELSE 0 END), 0)
                 AS embargoed_bytes,
               COALESCE(SUM(is_withdrawn), 0) AS withdrawn_count,
               COALESCE(SUM(CASE WHEN is_withdrawn THEN size_bytes ELSE 0 END), 0)
                 AS withdrawn_bytes,
               COALESCE(SUM(is_archived), 0) AS archived_count,
               COALESCE(SUM(CASE WHEN is_archived THEN size_bytes ELSE 0 END), 0)
                 AS archived_bytes
        FROM dimension_rows
        GROUP BY dimension, dimension_key
        """,
        params,
    )


def embargo_counts(store: Store, *, on_date: str) -> dict[str, int]:
    """Public/embargoed/withdrawn counts and bytes as of a date.

    Shared with ``archive embargo`` so the two surfaces cannot disagree
    about what embargoed means.
    """
    on = parse_date(on_date, "on_date").isoformat()
    rows = _holdings(store, {"as_of": on, "from_ts": None, "to_ts": None})
    total = next((row for row in rows if row["dimension"] == "total"), None)
    counts = rp.int_fields(total, _FIELDS)
    return {
        "public_count": counts["public_count"],
        "embargoed_count": counts["embargoed_count"],
        "withdrawn_count": counts["withdrawn_count"],
        "public_bytes": counts["public_bytes"],
        "embargoed_bytes": counts["embargoed_bytes"],
        "total_count": counts["products"],
    }


def _dimension_section(rows: list[Row], dimension: str, key: str, limit: int, offset: int) -> Row:
    records = [
        {key: row["dimension_key"], **rp.int_fields(row, _FIELDS)}
        for row in rows
        if row["dimension"] == dimension
    ]
    records.sort(key=lambda record: str(record[key]))
    return rp.page_records(records, limit, offset)


def _by_location(store: Store, params: dict[str, object], limit: int, offset: int) -> Row:
    """Every location (even empty) plus an ``unassigned`` row when needed."""
    sql = """
        SELECT keys.location_code AS location_code, l.medium AS medium,
               l.status AS location_status,
               l.capacity_bytes AS capacity_bytes,
               l.used_bytes AS used_bytes,
               COUNT(p.code) AS products,
               COALESCE(SUM(p.size_bytes), 0) AS bytes
        FROM (SELECT code AS location_code FROM archive_locations
              UNION SELECT 'unassigned' WHERE EXISTS (
                SELECT 1 FROM data_products p
                WHERE p.archive_location_code IS NULL
                  AND (:from_ts IS NULL OR p.created_at >= :from_ts)
                  AND (:to_ts IS NULL OR p.created_at < :to_ts))) keys
        LEFT JOIN archive_locations l ON l.code = keys.location_code
        LEFT JOIN data_products p
          ON (p.archive_location_code = keys.location_code
              OR (keys.location_code = 'unassigned'
                  AND p.archive_location_code IS NULL))
         AND (:from_ts IS NULL OR p.created_at >= :from_ts)
         AND (:to_ts IS NULL OR p.created_at < :to_ts)
        GROUP BY keys.location_code, l.medium, l.status,
                 l.capacity_bytes, l.used_bytes
        """
    rows, total = rp.paged_section(
        store, sql, params, order_by="location_code", page=(limit, offset)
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
        """
        SELECT month, products, bytes,
               SUM(products) OVER (ORDER BY month) AS cumulative_products,
               SUM(bytes) OVER (ORDER BY month) AS cumulative_bytes
        FROM (SELECT substr(p.created_at, 1, 7) AS month,
                     COUNT(*) AS products,
                     COALESCE(SUM(p.size_bytes), 0) AS bytes
              FROM data_products p
              WHERE (:from_ts IS NULL OR p.created_at >= :from_ts)
                AND (:to_ts IS NULL OR p.created_at < :to_ts)
              GROUP BY month)
        """,
        params,
        order_by="month",
        page=(limit, offset),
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
    store: Store, *, as_of: str | None = None, window: rp.ReportWindow | None = None
) -> dict[str, object]:
    """Holdings by type/status/location, embargo state, growth (module doc)."""
    window = window or rp.ReportWindow()
    span = window.span()
    limit, offset = window.limit, window.offset
    as_of_date = rp.as_of_date(as_of)
    params: dict[str, object] = {"as_of": as_of_date, **span.params()}
    holdings = _holdings(store, params)
    total_row = next((row for row in holdings if row["dimension"] == "total"), None)
    totals: dict[str, Any] = rp.int_fields(total_row, _FIELDS)
    locations = store.query_one(
        "SELECT COUNT(*) AS locations, "
        "COALESCE(SUM(capacity_bytes), 0) AS capacity_bytes, "
        "COALESCE(SUM(used_bytes), 0) AS used_bytes FROM archive_locations"
    )
    totals.update(rp.int_fields(locations, ("locations", "capacity_bytes", "used_bytes")))
    sections = {
        "by_type": _dimension_section(holdings, "by_type", "product_type", limit, offset),
        "by_status": _dimension_section(holdings, "by_status", "status", limit, offset),
        "by_location": _by_location(store, params, limit, offset),
        "growth_by_month": _growth(store, params, limit, offset),
    }
    filters: dict[str, object] = {**span.filters(), "as_of": as_of_date}
    return rp.envelope("archive", filters, totals, sections)
