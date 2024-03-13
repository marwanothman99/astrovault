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
"""

from __future__ import annotations

from typing import Any

from astrovault import reports_common as rp
from astrovault import validation as v
from astrovault.declarations import CREDIT_KINDS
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

# In-range issued/paid invoices with payments-to-as-of attached.
_INVOICES = (
    "WITH inv_pop AS ("  # noqa: S608
    "SELECT i.*, COALESCE(p.paid_cents, 0) AS paid_to_as_of "
    "FROM invoices i LEFT JOIN ("
    "SELECT invoice_code, SUM(amount_cents) AS paid_cents FROM invoice_payments "
    "WHERE paid_on <= :as_of GROUP BY invoice_code"
    ") p ON p.invoice_code = i.code "
    "WHERE i.status IN ('issued', 'paid') "
    "AND (:institution IS NULL OR i.institution_code = :institution) AND "
    + rp.date_in_range("i.issued_on")
    + ") "
)
_INVOICE_AGG = (
    "COUNT(*) AS invoices, COALESCE(SUM(i.total_cents), 0) AS invoiced_cents, "
    "COALESCE(SUM(i.total_cents - i.paid_to_as_of), 0) AS outstanding_cents, "
    "COALESCE(SUM(i.status = 'issued' AND i.due_on < :as_of "
    "AND i.total_cents > i.paid_to_as_of), 0) AS overdue_invoices, "
    "COALESCE(SUM(CASE WHEN i.status = 'issued' AND i.due_on < :as_of "
    "AND i.total_cents > i.paid_to_as_of "
    "THEN i.total_cents - i.paid_to_as_of ELSE 0 END), 0) AS overdue_cents"
)
_PAYMENTS = (
    "SELECT i.institution_code AS institution_code, "
    "substr(p.paid_on, 1, 7) AS month, COUNT(*) AS payments, "
    "COALESCE(SUM(p.amount_cents), 0) AS paid_cents "
    "FROM invoice_payments p JOIN invoices i ON i.code = p.invoice_code "
    "WHERE (:institution IS NULL OR i.institution_code = :institution) AND "
    + rp.date_in_range("p.paid_on")
    + " GROUP BY i.institution_code, month"
)
_DRAFTS = (
    "SELECT institution_code, "  # noqa: S608
    "COALESCE(SUM(status = 'draft'), 0) AS draft_invoices, "
    "COALESCE(SUM(status = 'void'), 0) AS void_invoices FROM invoices "
    "WHERE status IN ('draft', 'void') "
    "AND (:institution IS NULL OR institution_code = :institution) AND "
    + rp.ts_in_range("created_at")
    + " GROUP BY institution_code"
)


def _invoice_totals(store: Store, params: dict[str, object]) -> dict[str, int]:
    row = store.query_one(
        _INVOICES + f"SELECT {_INVOICE_AGG} FROM inv_pop i",  # noqa: S608
        params,
    )
    paid = store.query_one(
        "SELECT COALESCE(SUM(payments), 0) AS payments, "  # noqa: S608
        "COALESCE(SUM(paid_cents), 0) AS paid_cents "
        f"FROM ({_PAYMENTS})",
        params,
    )
    drafts = store.query_one(
        "SELECT COALESCE(SUM(draft_invoices), 0) AS draft_invoices, "  # noqa: S608
        f"COALESCE(SUM(void_invoices), 0) AS void_invoices FROM ({_DRAFTS})",
        params,
    )
    totals: dict[str, int] = {}
    for source in (row, paid, drafts):
        if source:
            totals.update({key: int(value) for key, value in source.items() if value is not None})
    return {field: totals.get(field, 0) for field in _INVOICE_FIELDS}


def _by_institution(store: Store, params: dict[str, object], limit: int, offset: int) -> Row:
    sql = (
        _INVOICES + "SELECT inst.code AS institution_code, "  # noqa: S608
        "COALESCE(inv.invoices, 0) AS invoices, "
        "COALESCE(inv.invoiced_cents, 0) AS invoiced_cents, "
        "COALESCE(pay.paid_cents, 0) AS paid_cents, "
        "COALESCE(pay.payments, 0) AS payments, "
        "COALESCE(inv.outstanding_cents, 0) AS outstanding_cents, "
        "COALESCE(inv.overdue_invoices, 0) AS overdue_invoices, "
        "COALESCE(inv.overdue_cents, 0) AS overdue_cents, "
        "COALESCE(d.draft_invoices, 0) AS draft_invoices, "
        "COALESCE(d.void_invoices, 0) AS void_invoices "
        "FROM institutions inst "
        "LEFT JOIN (SELECT i.institution_code AS institution_code, "
        f"{_INVOICE_AGG} FROM inv_pop i GROUP BY i.institution_code) inv "
        "ON inv.institution_code = inst.code "
        "LEFT JOIN (SELECT institution_code, SUM(payments) AS payments, "
        f"SUM(paid_cents) AS paid_cents FROM ({_PAYMENTS}) "
        "GROUP BY institution_code) pay ON pay.institution_code = inst.code "
        f"LEFT JOIN ({_DRAFTS}) d ON d.institution_code = inst.code "
        "WHERE (:institution IS NULL OR inst.code = :institution)"
    )
    rows, total = rp.paged_section(
        store, sql, params, order_by="institution_code", limit=limit, offset=offset
    )
    records = [
        {"institution_code": row["institution_code"], **rp.int_fields(row, _INVOICE_FIELDS)}
        for row in rows
    ]
    return rp.section(records, total, limit, offset)


def _by_month(store: Store, params: dict[str, object], limit: int, offset: int) -> Row:
    sql = (
        _INVOICES + "SELECT keys.month AS month, "  # noqa: S608
        "COALESCE(inv.invoices, 0) AS invoices, "
        "COALESCE(inv.invoiced_cents, 0) AS invoiced_cents, "
        "COALESCE(pay.paid_cents, 0) AS paid_cents, "
        "COALESCE(pay.payments, 0) AS payments, "
        "COALESCE(inv.outstanding_cents, 0) AS outstanding_cents, "
        "COALESCE(inv.overdue_invoices, 0) AS overdue_invoices, "
        "COALESCE(inv.overdue_cents, 0) AS overdue_cents "
        "FROM (SELECT substr(issued_on, 1, 7) AS month FROM inv_pop "
        f"UNION SELECT month FROM ({_PAYMENTS})) keys "
        "LEFT JOIN (SELECT substr(i.issued_on, 1, 7) AS month, "
        f"{_INVOICE_AGG} FROM inv_pop i GROUP BY month) inv ON inv.month = keys.month "
        "LEFT JOIN (SELECT month, SUM(payments) AS payments, "
        f"SUM(paid_cents) AS paid_cents FROM ({_PAYMENTS}) GROUP BY month) pay "
        "ON pay.month = keys.month"
    )
    rows, total = rp.paged_section(store, sql, params, order_by="month", limit=limit, offset=offset)
    fields = tuple(f for f in _INVOICE_FIELDS if f not in ("draft_invoices", "void_invoices"))
    records = [{"month": row["month"], **rp.int_fields(row, fields)} for row in rows]
    return rp.section(records, total, limit, offset)


def _credits(store: Store, params: dict[str, object], limit: int, offset: int) -> Row:
    kind_columns = ", ".join(
        f"COALESCE(SUM(CASE WHEN t.kind = '{kind}' THEN t.delta_minutes "
        f"ELSE 0 END), 0) AS {kind.replace('-', '_')}_minutes"
        for kind in CREDIT_KINDS
    )
    sql = (
        "SELECT inst.code AS institution_code, "  # noqa: S608
        f"{kind_columns}, COALESCE(SUM(t.delta_minutes), 0) AS net_minutes, "
        "COALESCE(a.balance_minutes, 0) AS balance_minutes "
        "FROM institutions inst "
        "LEFT JOIN credit_accounts a ON a.institution_code = inst.code "
        "LEFT JOIN credit_transactions t ON t.institution_code = inst.code AND "
        + rp.ts_in_range("t.created_at")
        + " WHERE (:institution IS NULL OR inst.code = :institution) "
        "GROUP BY inst.code, a.balance_minutes"
    )
    rows, total = rp.paged_section(
        store, sql, params, order_by="institution_code", limit=limit, offset=offset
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
_VISITOR_AGG = (
    "COUNT(DISTINCT p.code) AS programs, COUNT(b.code) AS bookings, "
    "COALESCE(SUM(CASE WHEN b.status IN ('confirmed', 'checked-in') "
    "THEN b.party_size ELSE 0 END), 0) AS seated_party_size, "
    "COALESCE(SUM(b.amount_cents), 0) AS gross_cents, "
    "COALESCE(SUM(CASE WHEN b.status IN ('confirmed', 'checked-in', 'no-show') "
    "THEN b.amount_cents - b.refund_cents ELSE 0 END), 0) AS revenue_cents, "
    "COALESCE(SUM(b.refund_cents), 0) AS refund_cents"
)
_VISITOR_FROM = (
    "FROM visitor_programs p LEFT JOIN bookings b ON b.program_code = p.code "
    "WHERE (:site IS NULL OR p.site_code = :site) AND " + rp.ts_in_range("p.starts_at")
)


def _visitor(store: Store, params: dict[str, object], limit: int, offset: int) -> Row:
    rows, total = rp.paged_section(
        store,
        f"SELECT p.site_code AS site_code, p.kind AS kind, {_VISITOR_AGG} "
        f"{_VISITOR_FROM} GROUP BY p.site_code, p.kind",
        params,
        order_by="site_code, kind",
        limit=limit,
        offset=offset,
    )
    records = [
        {"site_code": row["site_code"], "kind": row["kind"], **rp.int_fields(row, _VISITOR_FIELDS)}
        for row in rows
    ]
    return rp.section(records, total, limit, offset)


def billing_report(
    store: Store,
    *,
    institution_code: str | None = None,
    site_code: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    as_of: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, object]:
    """Invoice, credit, and visitor-program money (see module doc)."""
    institution = rp.known_code(
        store, "institutions", "institution", institution_code, "institution_code"
    )
    site = rp.known_code(store, "sites", "site", site_code, "site_code")
    span = rp.parse_range(from_date, to_date)
    as_of_date = (
        v.parse_date(as_of, "as_of").isoformat() if as_of else v.utc_now().date().isoformat()
    )
    params: dict[str, object] = {
        "institution": institution,
        "site": site,
        "as_of": as_of_date,
        **span.params(),
    }
    totals: dict[str, Any] = dict(_invoice_totals(store, params))
    credit_row = store.query_one(
        "SELECT COALESCE(SUM(t.delta_minutes), 0) AS credit_net_minutes "
        "FROM credit_transactions t WHERE "
        "(:institution IS NULL OR t.institution_code = :institution) AND "
        + rp.ts_in_range("t.created_at"),
        params,
    )
    balance_row = store.query_one(
        "SELECT COALESCE(SUM(balance_minutes), 0) AS credit_balance_minutes "
        "FROM credit_accounts WHERE "
        "(:institution IS NULL OR institution_code = :institution)",
        params,
    )
    visitor_row = store.query_one(
        f"SELECT {_VISITOR_AGG} {_VISITOR_FROM}",
        params,
    )
    totals.update(rp.int_fields(credit_row, ("credit_net_minutes",)))
    totals.update(rp.int_fields(balance_row, ("credit_balance_minutes",)))
    visitor = rp.int_fields(visitor_row, _VISITOR_FIELDS)
    totals.update({f"visitor_{key}": value for key, value in visitor.items()})
    sections = {
        "invoices_by_institution": _by_institution(store, params, limit, offset),
        "invoices_by_month": _by_month(store, params, limit, offset),
        "credits_by_institution": _credits(store, params, limit, offset),
        "visitor_by_site_kind": _visitor(store, params, limit, offset),
    }
    filters: dict[str, object] = {
        "institution_code": institution,
        "site_code": site,
        **span.filters(),
        "as_of": as_of_date,
    }
    return rp.envelope("billing", filters, totals, sections)
