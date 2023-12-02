"""Invoice payments, the overdue report, and invoice verification.

Payments are recorded against issued invoices only, in exact cents, and
the paid total is re-read inside the write transaction so concurrent
payments cannot jointly overpay. Partial payments leave the invoice
issued with a smaller outstanding amount; the payment that reaches the
total moves it to ``paid`` in the same transaction. Overdue is derived
(issued, due date passed, outstanding above zero) and its report exits 1
while anything is overdue, like the other partial-answer reports.
Verification reconciles stored totals against line sums and the tax rule,
and payment sums against totals and status, in one set-based query.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import PAYMENT_METHODS
from astrovault.errors import ConflictError, StateError, ValidationError
from astrovault.invoices import decorate_invoice
from astrovault.store import Row, Store


def record_payment(
    store: Store,
    *,
    actor: str,
    invoice_code: str,
    amount: str,
    paid_on: str,
    method: str,
    reference: str = "",
) -> Row:
    actor = v.require_actor(actor)
    invoice_code = v.require_code(invoice_code, "invoice_code")
    amount_cents = v.require_int(
        v.parse_money_cents(amount, "amount"), "amount_cents", minimum=1, maximum=10**12
    )
    paid_date = v.parse_date(paid_on, "paid_on")
    method = v.require_choice(method, PAYMENT_METHODS, "method")
    with store.transaction():
        invoice = store.fetch("invoices", invoice_code, "invoice")
        if invoice["status"] != "issued":
            raise StateError(
                f"invoice {invoice_code} is {invoice['status']}; "
                "payments are taken only on issued invoices",
                code="invoice_not_issued",
            )
        if invoice["issued_on"] and paid_date.isoformat() < str(invoice["issued_on"]):
            raise ValidationError(
                f"paid_on {paid_date} is before the invoice was issued "
                f"({invoice['issued_on']})",
                code="paid_before_issued",
            )
        paid = store.query_one(
            "SELECT COALESCE(SUM(amount_cents), 0) AS cents FROM invoice_payments "
            "WHERE invoice_code = ?",
            (invoice_code,),
        )
        already = int(paid["cents"]) if paid else 0
        total = int(invoice["total_cents"])
        if already + amount_cents > total:
            raise ConflictError(
                f"paying {v.format_money(amount_cents)} would bring invoice "
                f"{invoice_code} to {v.format_money(already + amount_cents)}, over its "
                f"total {v.format_money(total)} "
                f"({v.format_money(total - already)} outstanding)",
                code="invoice_overpayment",
            )
        payment_id = rc.insert_row(
            store,
            "invoice_payments",
            {
                "invoice_code": invoice_code,
                "amount_cents": amount_cents,
                "paid_on": paid_date.isoformat(),
                "method": method,
                "reference": v.optional_text(reference, "reference", max_length=500),
                "actor": actor,
            },
            stamp_updated=False,
        )
        settled = already + amount_cents == total
        if settled:
            store.conn.execute(
                "UPDATE invoices SET status = 'paid', updated_at = ? WHERE code = ?",
                (rc.now_text(), invoice_code),
            )
        store.audit(
            actor,
            "invoice.payment",
            "invoice",
            invoice_code,
            {
                "payment": payment_id,
                "amount_cents": amount_cents,
                "method": method,
                "outstanding_cents": total - already - amount_cents,
            },
        )
        payment = rc.fetch_by_id(store, "invoice_payments", payment_id, "invoice_payment")
        payment["amount"] = v.format_money(amount_cents)
        payment["invoice_status"] = "paid" if settled else "issued"
        payment["outstanding_cents"] = total - already - amount_cents
        payment["outstanding"] = v.format_money(total - already - amount_cents)
        return payment


def list_payments(
    store: Store, invoice_code: str, *, limit: int = 100, offset: int = 0
) -> tuple[list[Row], int]:
    store.fetch("invoices", v.require_code(invoice_code, "invoice_code"), "invoice")
    rows, total = rc.paged_rows(
        store,
        select="*",
        from_sql="FROM invoice_payments",
        where="WHERE invoice_code = :invoice",
        params={"invoice": invoice_code},
        order_by="id",
        limit=limit,
        offset=offset,
    )
    for row in rows:
        row["amount"] = v.format_money(int(row["amount_cents"]))
    return rows, total


def overdue_report(store: Store, *, as_of: str | None = None) -> dict[str, object]:
    """Issued invoices past due with money outstanding (exit 1 if any)."""
    day = v.parse_date(as_of, "as_of") if as_of else v.utc_now().date()
    rows = store.query(
        "SELECT i.*, COALESCE(p.paid_cents, 0) AS paid_cents, "
        "i.total_cents - COALESCE(p.paid_cents, 0) AS outstanding_cents "
        "FROM invoices i LEFT JOIN (SELECT invoice_code, SUM(amount_cents) AS paid_cents "
        "FROM invoice_payments GROUP BY invoice_code) p ON p.invoice_code = i.code "
        "WHERE i.status = 'issued' AND i.due_on < ? "
        "AND i.total_cents > COALESCE(p.paid_cents, 0) ORDER BY i.due_on, i.code",
        (day.isoformat(),),
    )
    invoices = [decorate_invoice(row) for row in rows]
    outstanding = sum(int(row["outstanding_cents"]) for row in invoices)
    return {
        "as_of": day.isoformat(),
        "overdue_count": len(invoices),
        "outstanding_cents": outstanding,
        "outstanding": v.format_money(outstanding),
        "invoices": invoices,
    }


def verify_invoices(store: Store) -> dict[str, object]:
    """Reconcile stored totals, tax, payments, and status (exit 1 on problems)."""
    rows = store.query(
        "SELECT i.code, i.status, i.tax_rate_basis_points, i.subtotal_cents, "
        "i.tax_cents, i.total_cents, "
        "COALESCE(l.lines_cents, 0) AS lines_cents, "
        "COALESCE(p.paid_cents, 0) AS paid_cents "
        "FROM invoices i "
        "LEFT JOIN (SELECT invoice_code, SUM(amount_cents) AS lines_cents "
        "FROM invoice_lines GROUP BY invoice_code) l ON l.invoice_code = i.code "
        "LEFT JOIN (SELECT invoice_code, SUM(amount_cents) AS paid_cents "
        "FROM invoice_payments GROUP BY invoice_code) p ON p.invoice_code = i.code "
        "ORDER BY i.code"
    )
    problems: list[dict[str, object]] = []
    for row in rows:
        issues = _invoice_issues(row)
        if issues:
            problems.append({"invoice_code": row["code"], "problems": issues})
    return {"ok": not problems, "invoices_checked": len(rows), "problems": problems}


def _invoice_issues(row: Row) -> list[str]:
    issues: list[str] = []
    subtotal, tax, total = (int(row[key]) for key in ("subtotal_cents", "tax_cents", "total_cents"))
    if int(row["lines_cents"]) != subtotal:
        issues.append(f"subtotal {subtotal} != sum of lines {row['lines_cents']}")
    expected_tax = v.tax_cents(subtotal, int(row["tax_rate_basis_points"]))
    if tax != expected_tax:
        issues.append(f"tax {tax} != round-half-even tax {expected_tax}")
    if total != subtotal + tax:
        issues.append(f"total {total} != subtotal + tax {subtotal + tax}")
    paid = int(row["paid_cents"])
    if paid > total:
        issues.append(f"payments {paid} exceed total {total}")
    if row["status"] == "paid" and paid != total:
        issues.append(f"status paid but payments {paid} != total {total}")
    if row["status"] == "issued" and total > 0 and paid == total:
        issues.append("payments reach the total but status is still issued")
    return issues
