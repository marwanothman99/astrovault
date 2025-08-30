"""Billing report: invoices, allocation credits, and visitor revenue.

Date attribution differs by subsystem because the money moves on
different days, and each is stated rather than hidden:

- Invoices are attributed to ``issued_on`` (draft/void counts to their
  creation date). ``invoiced_cents`` is issued+paid invoice totals;
  ``paid_cents`` is cash received in range (``paid_on``);
  ``outstanding_cents`` is in-range invoiced totals minus payments
  against them up to ``--as-of``; ``overdue`` is the derived state —
  still ``issued``, ``due_on`` before ``--as-of``, money outstanding.
- Credit minutes are ledger entries by creation date, signed per kind
  (charges/expiry negative), beside the current account balance.
- Visitor revenue is programs by start date; revenue is confirmed,
  checked-in, and no-show booking amounts minus their refunds (the
  ``program report`` rule), refunds total every refund recorded.

``--institution`` filters invoices and credits, ``--site`` filters
visitor programs; both codes are validated either way.

Invoice totals and the by-institution/by-month sections come from
one literal dimension-union statement over the invoice, payment,
and draft populations; visitor totals and its section likewise.
No SQL is assembled from fragments.
"""

from __future__ import annotations

from typing import Any

from astrovault import reports_common as rp
from astrovault.reports_billing_sections import credits_section, visitor_parts
from astrovault.store import Row, Store

_INVOICE_FIELDS = (
    "invoices",
    "invoiced_cents",
    "paid_cents",
    "payments",
    "outstanding_cents",
    "overdue_invoices",
    "overdue_cents",
    "draft_invoices",
    "void_invoices",
)

_MONTH_FIELDS = tuple(
    field for field in _INVOICE_FIELDS if field not in ("draft_invoices", "void_invoices")
)


def _invoice_rows(store: Store, params: dict[str, object]) -> list[Row]:
    """Totals/by-institution/by-month invoice aggregates, one query.

    The by-institution dimension lists every institution (zero-filled),
    the by-month dimension every month with invoices or payments, and
    the total dimension the whole filtered population.
    """
    return store.query(
        """
        WITH invoice_pop AS (
          SELECT i.institution_code AS institution_code,
                 substr(i.issued_on, 1, 7) AS month,
                 i.status AS status, i.due_on AS due_on,
                 i.total_cents AS total_cents,
                 COALESCE(p.paid_cents, 0) AS paid_to_as_of
          FROM invoices i
          LEFT JOIN (SELECT invoice_code, SUM(amount_cents) AS paid_cents
                     FROM invoice_payments
                     WHERE paid_on <= :as_of
                     GROUP BY invoice_code) p ON p.invoice_code = i.code
          WHERE i.status IN ('issued', 'paid')
            AND (:institution IS NULL OR i.institution_code = :institution)
            AND (:from_date IS NULL OR i.issued_on >= :from_date)
            AND (:to_date IS NULL OR i.issued_on <= :to_date)
        ),
        payment_pop AS (
          SELECT i.institution_code AS institution_code,
                 substr(p.paid_on, 1, 7) AS month,
                 p.amount_cents AS amount_cents
          FROM invoice_payments p
          JOIN invoices i ON i.code = p.invoice_code
          WHERE (:institution IS NULL OR i.institution_code = :institution)
            AND (:from_date IS NULL OR p.paid_on >= :from_date)
            AND (:to_date IS NULL OR p.paid_on <= :to_date)
        ),
        draft_pop AS (
          SELECT institution_code, status
          FROM invoices
          WHERE status IN ('draft', 'void')
            AND (:institution IS NULL OR institution_code = :institution)
            AND (:from_ts IS NULL OR created_at >= :from_ts)
            AND (:to_ts IS NULL OR created_at < :to_ts)
        ),
        invoice_rows AS (
          SELECT 'total' AS dimension, NULL AS institution_code,
                 NULL AS month, status, due_on, total_cents, paid_to_as_of
          FROM invoice_pop
          UNION ALL
          SELECT 'by_institution', institution_code, NULL,
                 status, due_on, total_cents, paid_to_as_of FROM invoice_pop
          UNION ALL
          SELECT 'by_month', NULL, month,
                 status, due_on, total_cents, paid_to_as_of FROM invoice_pop
        ),
        payment_rows AS (
          SELECT 'total' AS dimension, NULL AS institution_code,
                 NULL AS month, amount_cents FROM payment_pop
          UNION ALL
          SELECT 'by_institution', institution_code, NULL,
                 amount_cents FROM payment_pop
          UNION ALL
          SELECT 'by_month', NULL, month, amount_cents FROM payment_pop
        ),
        draft_rows AS (
          SELECT 'total' AS dimension, NULL AS institution_code,
                 NULL AS month, status FROM draft_pop
          UNION ALL
          SELECT 'by_institution', institution_code, NULL,
                 status FROM draft_pop
        ),
        keys AS (
          SELECT dimension, institution_code, month FROM invoice_rows
          UNION
          SELECT dimension, institution_code, month FROM payment_rows
          UNION
          SELECT dimension, institution_code, month FROM draft_rows
          UNION
          SELECT 'by_institution', code, NULL FROM institutions
          WHERE (:institution IS NULL OR code = :institution)
        ),
        invoice_groups AS (
          SELECT dimension, institution_code, month,
                 COUNT(*) AS invoices,
                 COALESCE(SUM(total_cents), 0) AS invoiced_cents,
                 COALESCE(SUM(total_cents - paid_to_as_of), 0)
                   AS outstanding_cents,
                 COALESCE(SUM(status = 'issued' AND due_on < :as_of
                              AND total_cents > paid_to_as_of), 0)
                   AS overdue_invoices,
                 COALESCE(SUM(CASE WHEN status = 'issued'
                                    AND due_on < :as_of
                                    AND total_cents > paid_to_as_of
                                   THEN total_cents - paid_to_as_of
                                   ELSE 0 END), 0) AS overdue_cents
          FROM invoice_rows
          GROUP BY dimension, institution_code, month
        ),
        payment_groups AS (
          SELECT dimension, institution_code, month,
                 COUNT(*) AS payments,
                 COALESCE(SUM(amount_cents), 0) AS paid_cents
          FROM payment_rows
          GROUP BY dimension, institution_code, month
        ),
        draft_groups AS (
          SELECT dimension, institution_code, month,
                 COALESCE(SUM(status = 'draft'), 0) AS draft_invoices,
                 COALESCE(SUM(status = 'void'), 0) AS void_invoices
          FROM draft_rows
          GROUP BY dimension, institution_code, month
        )
        SELECT keys.dimension AS dimension,
               keys.institution_code AS institution_code,
               keys.month AS month,
               COALESCE(inv.invoices, 0) AS invoices,
               COALESCE(inv.invoiced_cents, 0) AS invoiced_cents,
               COALESCE(pay.paid_cents, 0) AS paid_cents,
               COALESCE(pay.payments, 0) AS payments,
               COALESCE(inv.outstanding_cents, 0) AS outstanding_cents,
               COALESCE(inv.overdue_invoices, 0) AS overdue_invoices,
               COALESCE(inv.overdue_cents, 0) AS overdue_cents,
               COALESCE(d.draft_invoices, 0) AS draft_invoices,
               COALESCE(d.void_invoices, 0) AS void_invoices
        FROM keys
        LEFT JOIN invoice_groups inv
          ON inv.dimension = keys.dimension
         AND inv.institution_code IS keys.institution_code
         AND inv.month IS keys.month
        LEFT JOIN payment_groups pay
          ON pay.dimension = keys.dimension
         AND pay.institution_code IS keys.institution_code
         AND pay.month IS keys.month
        LEFT JOIN draft_groups d
          ON d.dimension = keys.dimension
         AND d.institution_code IS keys.institution_code
         AND d.month IS keys.month
        """,
        params,
    )


def billing_report(
    store: Store,
    *,
    institution_code: str | None = None,
    site_code: str | None = None,
    as_of: str | None = None,
    window: rp.ReportWindow | None = None,
) -> dict[str, object]:
    """Invoice, credit, and visitor-program money (see module doc)."""
    institution = rp.known_code(
        store, "institutions", "institution", institution_code, "institution_code"
    )
    site = rp.known_code(store, "sites", "site", site_code, "site_code")
    window = window or rp.ReportWindow()
    span = window.span()
    limit, offset = window.limit, window.offset
    as_of_date = rp.as_of_date(as_of)
    params: dict[str, object] = {
        "institution": institution,
        "site": site,
        "as_of": as_of_date,
        **span.params(),
    }
    invoice_rows = _invoice_rows(store, params)
    total_row = next((row for row in invoice_rows if row["dimension"] == "total"), None)
    totals: dict[str, Any] = rp.int_fields(total_row, _INVOICE_FIELDS)
    by_institution = [
        {"institution_code": row["institution_code"], **rp.int_fields(row, _INVOICE_FIELDS)}
        for row in invoice_rows
        if row["dimension"] == "by_institution"
    ]
    by_institution.sort(key=lambda record: str(record["institution_code"]))
    by_month = [
        {"month": row["month"], **rp.int_fields(row, _MONTH_FIELDS)}
        for row in invoice_rows
        if row["dimension"] == "by_month"
    ]
    by_month.sort(key=lambda record: str(record["month"]))
    credit_row = store.query_one(
        """
        SELECT COALESCE(SUM(t.delta_minutes), 0) AS credit_net_minutes
        FROM credit_transactions t
        WHERE (:institution IS NULL OR t.institution_code = :institution)
          AND (:from_ts IS NULL OR t.created_at >= :from_ts)
          AND (:to_ts IS NULL OR t.created_at < :to_ts)
        """,
        params,
    )
    balance_row = store.query_one(
        """
        SELECT COALESCE(SUM(balance_minutes), 0) AS credit_balance_minutes
        FROM credit_accounts
        WHERE (:institution IS NULL OR institution_code = :institution)
        """,
        params,
    )
    visitor, visitor_section = visitor_parts(store, params, limit, offset)
    totals.update(rp.int_fields(credit_row, ("credit_net_minutes",)))
    totals.update(rp.int_fields(balance_row, ("credit_balance_minutes",)))
    totals.update({f"visitor_{key}": value for key, value in visitor.items()})
    sections = {
        "invoices_by_institution": rp.page_records(by_institution, limit, offset),
        "invoices_by_month": rp.page_records(by_month, limit, offset),
        "credits_by_institution": credits_section(store, params, limit, offset),
        "visitor_by_site_kind": visitor_section,
    }
    filters: dict[str, object] = {
        "institution_code": institution,
        "site_code": site,
        **span.filters(),
        "as_of": as_of_date,
    }
    return rp.envelope("billing", filters, totals, sections)
