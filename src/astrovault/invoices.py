"""Invoicing institutions for telescope time and visitor programs.

Currency is fixed USD and every amount is integer cents parsed exactly
from decimal text. An invoice starts as a draft: lines are added while it
is a draft, and stored subtotal/tax/total are recomputed in the same
transaction as each line. Tax is a basis-point rate applied to the
subtotal with round-half-even integer arithmetic. Issuing requires at
least one line, a positive total, and a due date on or after the issue
date. ``overdue`` is derived — issued, past due, still outstanding — and
never stored, so it can never disagree with the calendar or the payments.

A line is one of two kinds: ``quantity`` (whole units times a unit price)
or ``minutes`` (minutes at an hourly rate, round-half-even to cents, the
same rule that prices allocations). A line may cite its source — an
allocation, an observing run, or a visitor program — validated to exist.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import INVOICE_STATUSES, INVOICE_TRANSITIONS
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.notification_events import notify_invoice_issued
from astrovault.store import Row, Store

MAX_TAX_BASIS_POINTS = 10_000

_INVOICE_SELECT = (
    "i.*, COALESCE(p.paid_cents, 0) AS paid_cents, "
    "i.total_cents - COALESCE(p.paid_cents, 0) AS outstanding_cents"
)
_INVOICE_FROM = (
    "FROM invoices i LEFT JOIN (SELECT invoice_code, SUM(amount_cents) AS paid_cents "
    "FROM invoice_payments GROUP BY invoice_code) p ON p.invoice_code = i.code"
)


def decorate_invoice(row: Row) -> Row:
    """Attach formatted money and the derived overdue flag to an invoice."""
    for field in ("subtotal", "tax", "total", "paid", "outstanding"):
        row[field] = v.format_money(int(row.get(f"{field}_cents") or 0))
    today = v.utc_now().date().isoformat()
    row["is_overdue"] = bool(
        row["status"] == "issued"
        and row.get("due_on")
        and str(row["due_on"]) < today
        and int(row.get("outstanding_cents") or 0) > 0
    )
    return row


def create_invoice(
    store: Store,
    *,
    actor: str,
    code: str,
    institution_code: str,
    notes: str = "",
    tax_rate_basis_points: int = 0,
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    notes = v.optional_text(notes, "notes")
    institution_code = v.require_code(institution_code, "institution_code")
    values: dict[str, object] = {
        "code": code,
        "institution_code": institution_code,
        "status": "draft",
        "currency": "USD",
        "tax_rate_basis_points": v.require_int(
            tax_rate_basis_points, "tax_rate_basis_points", minimum=0, maximum=MAX_TAX_BASIS_POINTS
        ),
        "notes": notes,
    }
    with store.transaction():
        rc.ensure_absent(store, "invoices", code, "invoice")
        store.fetch("institutions", institution_code, "institution")
        rc.insert_row(store, "invoices", values)
        store.audit(
            actor,
            "invoice.create",
            "invoice",
            code,
            {"institution": institution_code, "tax_bps": values["tax_rate_basis_points"]},
        )
        return get_invoice(store, code)


def get_invoice(store: Store, code: str) -> Row:
    code = v.require_code(code)
    row = store.query_one(f"SELECT {_INVOICE_SELECT} {_INVOICE_FROM} WHERE i.code = ?", (code,))
    if row is None:
        raise NotFoundError(f"invoice not found: {code}", code="invoice_not_found")
    return decorate_invoice(row)


def list_invoices(
    store: Store, *, institution_code: str | None = None, page: rc.Page | None = None
) -> tuple[list[Row], int]:
    """List invoices; ``--status overdue`` selects the derived state."""
    page = page or rc.Page()
    status = v.optional_choice(page.status, INVOICE_STATUSES, "status")
    pattern = f"%{v.escape_like(page.search)}%" if page.search else None
    today = v.utc_now().date().isoformat()
    rows, total = rc.paged_rows(
        store,
        select=_INVOICE_SELECT,
        from_sql=_INVOICE_FROM,
        where=(
            "WHERE (:institution IS NULL OR i.institution_code = :institution) "
            "AND (:pattern IS NULL OR i.code LIKE :pattern ESCAPE '\\' "
            "OR i.notes LIKE :pattern ESCAPE '\\') "
            "AND (:status IS NULL OR i.status = :status) "
            "AND (:overdue = 0 OR (i.status = 'issued' AND i.due_on < :today "
            "AND i.total_cents > COALESCE(p.paid_cents, 0)))"
        ),
        params={
            "institution": v.optional_code(institution_code, "institution_code"),
            "pattern": pattern,
            "status": None if status == "overdue" else status,
            "overdue": int(status == "overdue"),
            "today": today,
        },
        order_by="i.code",
        limit=page.limit,
        offset=page.offset,
    )
    return [decorate_invoice(row) for row in rows], total


def recompute_totals(store: Store, invoice: Row) -> tuple[int, int, int]:
    row = store.query_one(
        "SELECT COALESCE(SUM(amount_cents), 0) AS subtotal FROM invoice_lines "
        "WHERE invoice_code = ?",
        (invoice["code"],),
    )
    subtotal = int(row["subtotal"]) if row else 0
    tax = v.tax_cents(subtotal, int(invoice["tax_rate_basis_points"]))
    rc.update_row(
        store,
        "invoices",
        invoice["code"],
        {"subtotal_cents": subtotal, "tax_cents": tax, "total_cents": subtotal + tax},
    )
    return subtotal, tax, subtotal + tax


def issue_invoice(store: Store, *, actor: str, code: str, issued_on: str, due_on: str) -> Row:
    actor, code = v.require_actor_code(actor, code)
    issued = v.parse_date(issued_on, "issued_on")
    due = v.parse_date(due_on, "due_on")
    if due < issued:
        raise ValidationError(
            f"due_on {due} is before issued_on {issued}", code="due_before_issued"
        )
    with store.transaction():
        invoice = store.fetch("invoices", code, "invoice")
        rc.check_transition(str(invoice["status"]), "issued", INVOICE_TRANSITIONS, "invoice")
        lines = store.query_one(
            "SELECT COUNT(*) AS n FROM invoice_lines WHERE invoice_code = ?", (code,)
        )
        if not lines or int(lines["n"]) == 0:
            raise StateError(
                f"invoice {code} has no lines; add a line before issuing",
                code="invoice_has_no_lines",
            )
        if int(invoice["total_cents"]) <= 0:
            raise StateError(
                f"invoice {code} totals zero; a zero invoice is not issued",
                code="invoice_total_zero",
            )
        rc.update_row(
            store,
            "invoices",
            code,
            {"status": "issued", "issued_on": issued.isoformat(), "due_on": due.isoformat()},
        )
        issued_invoice = store.fetch("invoices", code, "invoice")
        notification = notify_invoice_issued(store, issued_invoice)
        store.audit(
            actor,
            "invoice.issue",
            "invoice",
            code,
            {
                "issued_on": issued.isoformat(),
                "due_on": due.isoformat(),
                "total_cents": invoice["total_cents"],
                "notification_id": notification["id"] if notification else None,
                "notification_skipped_no_contact": notification is None,
            },
        )
        return get_invoice(store, code)


def void_invoice(store: Store, *, actor: str, code: str) -> Row:
    """Void a draft or issued invoice that has taken no payments."""
    actor, code = v.require_actor_code(actor, code)
    with store.transaction():
        invoice = store.fetch("invoices", code, "invoice")
        rc.check_transition(str(invoice["status"]), "void", INVOICE_TRANSITIONS, "invoice")
        paid = store.query_one(
            "SELECT COALESCE(SUM(amount_cents), 0) AS cents FROM invoice_payments "
            "WHERE invoice_code = ?",
            (code,),
        )
        if paid and int(paid["cents"]) > 0:
            raise ConflictError(
                f"invoice {code} has {paid['cents']} cents of payments; "
                "only an unpaid invoice can be voided",
                code="invoice_has_payments",
            )
        rc.update_row(store, "invoices", code, {"status": "void"})
        store.audit(actor, "invoice.void", "invoice", code, {"from": invoice["status"]})
        return get_invoice(store, code)
