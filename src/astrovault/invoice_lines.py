"""Invoice lines: quantity and minutes charges against a draft invoice.

A line is one of two kinds: ``quantity`` (whole units times a unit price)
or ``minutes`` (minutes at an hourly rate, round-half-even to cents, the
same rule that prices allocations). A line may cite its source — an
allocation, an observing run, or a visitor program — validated to exist
inside the write transaction. Adding a line recomputes the invoice's
stored subtotal, tax, and total in the same transaction, so the stored
totals always equal the sum of the lines plus tax.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import INVOICE_LINE_KINDS
from astrovault.errors import NotFoundError, StateError, ValidationError
from astrovault.invoices import recompute_totals
from astrovault.store import Row, Store

MAX_LINE_QUANTITY = 1_000_000
MAX_LINE_MINUTES = 100_000 * 60


def add_invoice_line(
    store: Store,
    *,
    actor: str,
    invoice_code: str,
    description: str,
    line_kind: str = "quantity",
    quantity: int | None = None,
    quantity_minutes: int | None = None,
    unit_price: str,
    source_allocation_id: int | None = None,
    source_run_code: str | None = None,
    source_program_code: str | None = None,
) -> Row:
    actor = v.require_actor(actor)
    invoice_code = v.require_code(invoice_code, "invoice_code")
    line_kind = v.require_choice(line_kind, INVOICE_LINE_KINDS, "line_kind")
    unit_price_cents = v.require_int(
        v.parse_money_cents(unit_price, "unit_price"),
        "unit_price_cents",
        minimum=0,
        maximum=10**12,
    )
    amount_cents, quantity, quantity_minutes = _line_amount(
        line_kind, quantity, quantity_minutes, unit_price_cents
    )
    source_type, source_code = _line_source(
        source_allocation_id, source_run_code, source_program_code
    )
    values: dict[str, object] = {
        "invoice_code": invoice_code,
        "description": v.require_text(description, "description"),
        "line_kind": line_kind,
        "quantity": quantity,
        "quantity_minutes": quantity_minutes,
        "unit_price_cents": unit_price_cents,
        "amount_cents": amount_cents,
        "source_type": source_type,
        "source_code": source_code,
    }
    with store.transaction():
        invoice = store.fetch("invoices", invoice_code, "invoice")
        if invoice["status"] != "draft":
            raise StateError(
                f"invoice {invoice_code} is {invoice['status']}; "
                "lines are added only while it is a draft",
                code="invoice_not_draft",
            )
        _require_source(store, source_type, source_code)
        line_id = rc.insert_row(store, "invoice_lines", values, stamp_updated=False)
        totals = recompute_totals(store, invoice)
        store.audit(
            actor,
            "invoice.add_line",
            "invoice",
            invoice_code,
            {"line": line_id, "amount_cents": amount_cents, "total_cents": totals[2]},
        )
        line = rc.fetch_by_id(store, "invoice_lines", line_id, "invoice_line")
        line["amount"] = v.format_money(amount_cents)
        line["unit_price"] = v.format_money(unit_price_cents)
        line["invoice_total_cents"] = totals[2]
        return line


def _line_amount(
    line_kind: str, quantity: int | None, minutes: int | None, unit_price_cents: int
) -> tuple[int, int | None, int | None]:
    if line_kind == "quantity":
        if minutes is not None:
            raise ValidationError(
                "a quantity line takes --quantity, not --quantity-minutes",
                code="line_kind_mismatch",
            )
        units = v.require_int(quantity, "quantity", minimum=1, maximum=MAX_LINE_QUANTITY)
        return units * unit_price_cents, units, None
    if quantity is not None:
        raise ValidationError(
            "a minutes line takes --quantity-minutes, not --quantity",
            code="line_kind_mismatch",
        )
    mins = v.require_int(minutes, "quantity_minutes", minimum=1, maximum=MAX_LINE_MINUTES)
    return v.estimated_cost_cents(mins, unit_price_cents), None, mins


def _line_source(
    allocation_id: int | None, run_code: str | None, program_code: str | None
) -> tuple[str | None, str | None]:
    given = [
        ("allocation", str(allocation_id) if allocation_id is not None else None),
        ("run", v.optional_code(run_code, "source_run_code")),
        ("program", v.optional_code(program_code, "source_program_code")),
    ]
    chosen = [(kind, code) for kind, code in given if code is not None]
    if len(chosen) > 1:
        raise ValidationError(
            "a line cites at most one source (allocation, run, or program)",
            code="line_source_ambiguous",
        )
    if allocation_id is not None:
        v.require_int(allocation_id, "source_allocation_id", minimum=1, maximum=10**12)
    return chosen[0] if chosen else (None, None)


def _require_source(store: Store, source_type: str | None, source_code: str | None) -> None:
    if source_type == "allocation":
        row = store.query_one("SELECT id FROM allocations WHERE id = ?", (int(source_code or 0),))
        if row is None:
            raise NotFoundError(f"allocation not found: {source_code}", code="allocation_not_found")
    elif source_type == "run":
        store.fetch("observing_runs", str(source_code), "run")
    elif source_type == "program":
        store.fetch("visitor_programs", str(source_code), "program")


def list_invoice_lines(
    store: Store, invoice_code: str, *, limit: int = 100, offset: int = 0
) -> tuple[list[Row], int]:
    store.fetch("invoices", v.require_code(invoice_code, "invoice_code"), "invoice")
    rows, total = rc.paged_rows(
        store,
        select="*",
        from_sql="FROM invoice_lines",
        where="WHERE invoice_code = :invoice",
        params={"invoice": invoice_code},
        order_by="id",
        limit=limit,
        offset=offset,
    )
    for row in rows:
        row["amount"] = v.format_money(int(row["amount_cents"]))
        row["unit_price"] = v.format_money(int(row["unit_price_cents"]))
    return rows, total
