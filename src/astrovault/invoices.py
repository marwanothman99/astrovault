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

from collections.abc import Mapping

from astrovault.errors import conflict, missing, refuse, state
from astrovault.notification_events import notification_detail, notify_invoice_issued
from astrovault.registry_shapes import query_lister
from astrovault.registry_status import check_transition
from astrovault.registry_write import coded_values, ensure_absent, insert_row, update_row
from astrovault.store import Row, Store
from astrovault.validation_dates import parse_date, utc_now
from astrovault.validation_numbers import format_money, require_int, tax_cents
from astrovault.validation_text import escape_like, optional_text, require_actor_code, require_code
from astrovault.vocab_operations import INVOICE_STATUSES, INVOICE_TRANSITIONS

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
        row[field] = format_money(int(row.get(f"{field}_cents") or 0))
    today = utc_now().date().isoformat()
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
    actor, code = require_actor_code(actor, code)
    notes = optional_text(notes, "notes")
    institution_code = require_code(institution_code, "institution_code")
    values = coded_values(
        code,
        status="draft",
        institution_code=institution_code,
        currency="USD",
        tax_rate_basis_points=require_int(
            tax_rate_basis_points, "tax_rate_basis_points", minimum=0, maximum=MAX_TAX_BASIS_POINTS
        ),
        notes=notes,
    )
    with store.transaction():
        ensure_absent(store, "invoices", code, "invoice")
        store.fetch("institutions", institution_code, "institution")
        insert_row(store, "invoices", values)
        store.audit_action(
            actor,
            "invoice.create",
            code,
            institution=institution_code,
            tax_bps=values["tax_rate_basis_points"],
        )
        return get_invoice(store, code)


def get_invoice(store: Store, code: str) -> Row:
    code = require_code(code)
    row = store.query_one(f"SELECT {_INVOICE_SELECT} {_INVOICE_FROM} WHERE i.code = ?", (code,))
    if row is None:
        raise missing("invoice_not_found", f"invoice not found: {code}")
    return decorate_invoice(row)


def _search_extra(
    given: Mapping[str, object],
) -> tuple[str, dict[str, object], frozenset[str], dict[str, object]]:
    """Search plus derived-overdue clauses; ``--status overdue`` overrides."""
    search = given.get("search")
    status = given.get("status")
    return (
        "(:pattern IS NULL OR i.code LIKE :pattern ESCAPE '\\' "
        "OR i.notes LIKE :pattern ESCAPE '\\') "
        "AND (:overdue = 0 OR (i.status = 'issued' AND i.due_on < :today "
        "AND i.total_cents > COALESCE(p.paid_cents, 0)))",
        {
            "pattern": f"%{escape_like(str(search))}%" if search else None,
            "overdue": int(status == "overdue"),
            "today": utc_now().date().isoformat(),
        },
        frozenset({"search"}),
        {"i.status": None if status == "overdue" else status},
    )


# ``--status overdue`` selects the derived state (see _search_extra).
list_invoices = query_lister(
    _INVOICE_SELECT,
    _INVOICE_FROM,
    "i.code",
    {
        "institution_code": ("i.institution_code", None),
        "status": ("i.status", INVOICE_STATUSES),
    },
    enrich=decorate_invoice,
    extra=_search_extra,
)


def recompute_totals(store: Store, invoice: Row) -> tuple[int, int, int]:
    row = store.query_one(
        "SELECT COALESCE(SUM(amount_cents), 0) AS subtotal FROM invoice_lines "
        "WHERE invoice_code = ?",
        (invoice["code"],),
    )
    subtotal = int(row["subtotal"]) if row else 0
    tax = tax_cents(subtotal, int(invoice["tax_rate_basis_points"]))
    update_row(
        store,
        "invoices",
        invoice["code"],
        subtotal_cents=subtotal,
        tax_cents=tax,
        total_cents=subtotal + tax,
    )
    return subtotal, tax, subtotal + tax


def issue_invoice(store: Store, *, actor: str, code: str, issued_on: str, due_on: str) -> Row:
    actor, code = require_actor_code(actor, code)
    issued = parse_date(issued_on, "issued_on")
    due = parse_date(due_on, "due_on")
    if due < issued:
        raise refuse("due_before_issued", f"due_on {due} is before issued_on {issued}")
    with store.transaction():
        invoice = store.fetch("invoices", code, "invoice")
        check_transition(str(invoice["status"]), "issued", INVOICE_TRANSITIONS, "invoice")
        lines = store.query_one(
            "SELECT COUNT(*) AS n FROM invoice_lines WHERE invoice_code = ?", (code,)
        )
        if not lines or int(lines["n"]) == 0:
            raise state(
                "invoice_has_no_lines", f"invoice {code} has no lines; add a line before issuing"
            )
        if int(invoice["total_cents"]) <= 0:
            raise state(
                "invoice_total_zero", f"invoice {code} totals zero; a zero invoice is not issued"
            )
        update_row(
            store,
            "invoices",
            code,
            status="issued",
            issued_on=issued.isoformat(),
            due_on=due.isoformat(),
        )
        issued_invoice = store.fetch("invoices", code, "invoice")
        notification = notify_invoice_issued(store, issued_invoice)
        store.audit_action(
            actor,
            "invoice.issue",
            code,
            notification_detail(notification),
            issued_on=issued.isoformat(),
            due_on=due.isoformat(),
            total_cents=invoice["total_cents"],
        )
        return get_invoice(store, code)


def void_invoice(store: Store, *, actor: str, code: str) -> Row:
    """Void a draft or issued invoice that has taken no payments."""
    actor, code = require_actor_code(actor, code)
    with store.transaction():
        invoice = store.fetch("invoices", code, "invoice")
        check_transition(str(invoice["status"]), "void", INVOICE_TRANSITIONS, "invoice")
        paid = store.query_one(
            "SELECT COALESCE(SUM(amount_cents), 0) AS cents FROM invoice_payments "
            "WHERE invoice_code = ?",
            (code,),
        )
        if paid and int(paid["cents"]) > 0:
            raise conflict(
                "invoice_has_payments",
                f"invoice {code} has {paid['cents']} cents of payments; "
                "only an unpaid invoice can be voided",
            )
        update_row(store, "invoices", code, status="void")
        store.audit_action(actor, "invoice.void", code, **{"from": invoice["status"]})
        return get_invoice(store, code)
