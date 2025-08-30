"""Credit and visitor sections of the billing report.

Split from ``reports_billing`` so each module stays one screenful of
literal queries: credits by institution (one aggregate per declared
credit kind) and visitor revenue, whose totals and by-site/kind
section come from one dimension-union statement. Every query is one
literal statement with bound parameters.
"""

from __future__ import annotations

from astrovault import reports_common as rp
from astrovault.store import Row, Store
from astrovault.vocab_operations import CREDIT_KINDS


def credits_section(store: Store, params: dict[str, object], limit: int, offset: int) -> Row:
    # One literal aggregate per declared credit kind, in CREDIT_KINDS
    # order: grant, purchase, allocation-charge, refund, adjustment,
    # expiry.
    sql = """
        SELECT inst.code AS institution_code,
               COALESCE(SUM(CASE WHEN t.kind = 'grant' THEN t.delta_minutes
                            ELSE 0 END), 0) AS grant_minutes,
               COALESCE(SUM(CASE WHEN t.kind = 'purchase' THEN t.delta_minutes
                            ELSE 0 END), 0) AS purchase_minutes,
               COALESCE(SUM(CASE WHEN t.kind = 'allocation-charge' THEN t.delta_minutes
                            ELSE 0 END), 0) AS allocation_charge_minutes,
               COALESCE(SUM(CASE WHEN t.kind = 'refund' THEN t.delta_minutes
                            ELSE 0 END), 0) AS refund_minutes,
               COALESCE(SUM(CASE WHEN t.kind = 'adjustment' THEN t.delta_minutes
                            ELSE 0 END), 0) AS adjustment_minutes,
               COALESCE(SUM(CASE WHEN t.kind = 'expiry' THEN t.delta_minutes
                            ELSE 0 END), 0) AS expiry_minutes,
               COALESCE(SUM(t.delta_minutes), 0) AS net_minutes,
               COALESCE(a.balance_minutes, 0) AS balance_minutes
        FROM institutions inst
        LEFT JOIN credit_accounts a ON a.institution_code = inst.code
        LEFT JOIN credit_transactions t
          ON t.institution_code = inst.code
         AND (:from_ts IS NULL OR t.created_at >= :from_ts)
         AND (:to_ts IS NULL OR t.created_at < :to_ts)
        WHERE (:institution IS NULL OR inst.code = :institution)
        GROUP BY inst.code, a.balance_minutes
        """
    rows, total = rp.paged_section(
        store, sql, params, order_by="institution_code", page=(limit, offset)
    )
    fields = (
        *(f"{kind.replace('-', '_')}_minutes" for kind in CREDIT_KINDS),
        "net_minutes",
        "balance_minutes",
    )
    records = [
        {"institution_code": row["institution_code"], **rp.int_fields(row, fields)} for row in rows
    ]
    return rp.section(records, total, limit, offset)


_VISITOR_FIELDS = (
    "programs",
    "bookings",
    "seated_party_size",
    "gross_cents",
    "revenue_cents",
    "refund_cents",
)


def visitor_parts(
    store: Store, params: dict[str, object], limit: int, offset: int
) -> tuple[dict[str, int], Row]:
    """Visitor totals and the by-site/kind section in one query."""
    rows = store.query(
        """
        WITH visitor_pop AS (
          SELECT p.code AS program_code, p.site_code AS site_code,
                 p.kind AS kind, b.code AS booking_code,
                 b.status AS booking_status, b.party_size AS party_size,
                 b.amount_cents AS amount_cents,
                 b.refund_cents AS refund_cents
          FROM visitor_programs p
          LEFT JOIN bookings b ON b.program_code = p.code
          WHERE (:site IS NULL OR p.site_code = :site)
            AND (:from_ts IS NULL OR p.starts_at >= :from_ts)
            AND (:to_ts IS NULL OR p.starts_at < :to_ts)
        ),
        dimension_rows AS (
          SELECT 'total' AS dimension, NULL AS site_code, NULL AS kind,
                 program_code, booking_code, booking_status,
                 party_size, amount_cents, refund_cents FROM visitor_pop
          UNION ALL
          SELECT 'by_site_kind', site_code, kind,
                 program_code, booking_code, booking_status,
                 party_size, amount_cents, refund_cents FROM visitor_pop
        )
        SELECT dimension, site_code, kind,
               COUNT(DISTINCT program_code) AS programs,
               COUNT(booking_code) AS bookings,
               COALESCE(SUM(CASE WHEN booking_status IN
                                      ('confirmed', 'checked-in')
                                 THEN party_size ELSE 0 END), 0)
                 AS seated_party_size,
               COALESCE(SUM(amount_cents), 0) AS gross_cents,
               COALESCE(SUM(CASE WHEN booking_status IN
                                      ('confirmed', 'checked-in', 'no-show')
                                 THEN amount_cents - refund_cents
                                 ELSE 0 END), 0) AS revenue_cents,
               COALESCE(SUM(refund_cents), 0) AS refund_cents
        FROM dimension_rows
        GROUP BY dimension, site_code, kind
        """,
        params,
    )
    total_row = next((row for row in rows if row["dimension"] == "total"), None)
    records = [
        {"site_code": row["site_code"], "kind": row["kind"], **rp.int_fields(row, _VISITOR_FIELDS)}
        for row in rows
        if row["dimension"] == "by_site_kind"
    ]
    records.sort(key=lambda record: (str(record["site_code"]), str(record["kind"])))
    return rp.int_fields(total_row, _VISITOR_FIELDS), rp.page_records(records, limit, offset)
