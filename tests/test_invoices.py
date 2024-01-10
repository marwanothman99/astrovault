"""Invoicing: lines, tax rounding, payments, overdue, verification."""

import pytest

from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.invoice_lines import add_invoice_line, list_invoice_lines
from astrovault.invoice_payments import list_payments, overdue_report, record_payment, verify_invoices
from astrovault.invoices import (
    create_invoice,
    get_invoice,
    issue_invoice,
    list_invoices,
    void_invoice,
)
from astrovault.registry_common import Page
from astrovault.store import Store
from tests.conftest import ACTOR, call_with, raises_code


def make_invoice(store: Store, code: str = "inv-1", **overrides: object) -> dict:
    return call_with(
        store,
        create_invoice,
        {
            "actor": ACTOR,
            "code": code,
            "institution_code": "astro-inst",
        },
        overrides,
    )  # type: ignore[arg-type]


def add_line(store: Store, **overrides: object) -> dict:
    return call_with(
        store,
        add_invoice_line,
        {
            "actor": ACTOR,
            "invoice_code": "inv-1",
            "description": "Telescope time",
            "unit_price": "120.00",
        },
        overrides,
    )  # type: ignore[arg-type]


def issued_invoice(store: Store, code: str = "inv-1", **overrides: object) -> dict:
    make_invoice(store, code, **overrides)
    add_line(store, invoice_code=code, quantity=2)  # 2 x $120 = $240
    return issue_invoice(store, actor=ACTOR, code=code, issued_on="2027-05-01", due_on="2027-05-31")


def pay(store: Store, amount: str, **overrides: object) -> dict:
    return call_with(
        store,
        record_payment,
        {
            "actor": ACTOR,
            "invoice_code": "inv-1",
            "amount": amount,
            "paid_on": "2027-05-10",
            "method": "bank-transfer",
        },
        overrides,
    )  # type: ignore[arg-type]


def test_invoice_creation_and_lines(assets: Store) -> None:
    invoice = make_invoice(assets, tax_rate_basis_points=825)
    assert invoice["status"] == "draft" and invoice["currency"] == "USD"
    assert invoice["total_cents"] == 0 and invoice["is_overdue"] is False
    with raises_code(ConflictError, "invoice_exists"):
        make_invoice(assets)
    with raises_code(NotFoundError, "institution_not_found"):
        make_invoice(assets, "inv-x", institution_code="nowhere")
    with pytest.raises(ValidationError):  # tax over 100%
        make_invoice(assets, "inv-y", tax_rate_basis_points=10_001)
    line = add_line(assets, quantity=2)
    assert line["amount_cents"] == 24_000 and line["amount"] == "240.00"
    invoice = get_invoice(assets, "inv-1")
    assert invoice["subtotal_cents"] == 24_000
    assert invoice["tax_cents"] == 1980  # 8.25% of $240.00
    assert invoice["total_cents"] == 25_980 and invoice["total"] == "259.80"
    rows, total = list_invoice_lines(assets, "inv-1")
    assert total == 1 and rows[0]["line_kind"] == "quantity"
    with raises_code(NotFoundError, "invoice_not_found"):
        get_invoice(assets, "nowhere")
    with raises_code(NotFoundError, "invoice_not_found"):
        list_invoice_lines(assets, "nowhere")


def test_minutes_line_and_tax_rounding(assets: Store) -> None:
    make_invoice(assets, tax_rate_basis_points=500)  # 5%
    # 90 minutes at $1.01/hour = 151.5 cents -> round-half-even 152.
    line = add_line(
        assets,
        line_kind="minutes",
        quantity_minutes=90,
        unit_price="1.01",
        description="Ninety minutes",
    )
    assert line["amount_cents"] == 152 and line["quantity"] is None
    invoice = get_invoice(assets, "inv-1")
    assert invoice["subtotal_cents"] == 152
    assert invoice["tax_cents"] == 8  # 5% of 152 = 7.6 -> 8
    assert invoice["total_cents"] == 160
    with raises_code(ValidationError, "line_kind_mismatch"):
        add_line(assets, quantity=1, quantity_minutes=60)
    with raises_code(ValidationError, "line_kind_mismatch"):
        add_line(assets, line_kind="minutes", quantity=1, quantity_minutes=60)
    with pytest.raises(ValidationError):  # fractional cents refused
        add_line(assets, quantity=1, unit_price="9.999")
    with pytest.raises(ValidationError):  # negative unit price
        add_line(assets, quantity=1, unit_price="-5")
    with pytest.raises(ValidationError):  # zero quantity
        add_line(assets, quantity=0)


def test_line_sources_validated(assets: Store) -> None:
    from tests.test_visitor_programs import open_program

    make_invoice(assets)
    open_program(assets)
    line = add_line(assets, quantity=10, unit_price="12.50", source_program_code="pub-night")
    assert line["source_type"] == "program" and line["source_code"] == "pub-night"
    with raises_code(NotFoundError, "program_not_found"):
        add_line(assets, quantity=1, source_program_code="nowhere")
    with raises_code(NotFoundError, "run_not_found"):
        add_line(assets, quantity=1, source_run_code="nowhere")
    with raises_code(NotFoundError, "allocation_not_found"):
        add_line(assets, quantity=1, source_allocation_id=9999)
    with raises_code(ValidationError, "line_source_ambiguous"):
        add_line(assets, quantity=1, source_run_code="run-1", source_program_code="pub-night")


def test_issue_and_void_rules(assets: Store) -> None:
    make_invoice(assets)
    with raises_code(StateError, "invoice_has_no_lines"):
        issue_invoice(
            assets, actor=ACTOR, code="inv-1", issued_on="2027-05-01", due_on="2027-05-31"
        )
    add_line(assets, quantity=1, unit_price="0")  # a free line totals zero
    with raises_code(StateError, "invoice_total_zero"):
        issue_invoice(
            assets, actor=ACTOR, code="inv-1", issued_on="2027-05-01", due_on="2027-05-31"
        )
    add_line(assets, quantity=1)
    with raises_code(ValidationError, "due_before_issued"):
        issue_invoice(
            assets, actor=ACTOR, code="inv-1", issued_on="2027-05-31", due_on="2027-05-01"
        )
    invoice = issue_invoice(
        assets, actor=ACTOR, code="inv-1", issued_on="2027-05-01", due_on="2027-05-01"
    )
    assert invoice["status"] == "issued" and invoice["outstanding_cents"] == 12_000
    with raises_code(StateError, "invoice_not_draft"):
        add_line(assets, quantity=1)
    with pytest.raises(StateError):  # cannot issue twice
        issue_invoice(
            assets, actor=ACTOR, code="inv-1", issued_on="2027-05-02", due_on="2027-06-01"
        )
    assert void_invoice(assets, actor=ACTOR, code="inv-1")["status"] == "void"
    with pytest.raises(StateError):  # void is terminal
        void_invoice(assets, actor=ACTOR, code="inv-1")
    make_invoice(assets, "inv-2")
    assert void_invoice(assets, actor=ACTOR, code="inv-2")["status"] == "void"


def test_payments_partial_full_and_overpayment(assets: Store) -> None:
    make_invoice(assets)
    with raises_code(StateError, "invoice_not_issued"):  # still a draft
        pay(assets, "10.00")
    add_line(assets, quantity=2)  # $240 total
    issue_invoice(assets, actor=ACTOR, code="inv-1", issued_on="2027-05-01", due_on="2027-05-31")
    with raises_code(ValidationError, "paid_before_issued"):
        pay(assets, "10.00", paid_on="2027-04-30")
    with pytest.raises(ValidationError):  # unknown method
        pay(assets, "10.00", method="barter")
    with pytest.raises(ValidationError):  # fractional cents
        pay(assets, "10.005")
    with pytest.raises(ValidationError):  # zero payment
        pay(assets, "0")
    first = pay(assets, "100.00", reference="wire-1")
    assert first["invoice_status"] == "issued" and first["outstanding_cents"] == 14_000
    with raises_code(ConflictError, "invoice_overpayment"):
        pay(assets, "140.01")
    with raises_code(ConflictError, "invoice_has_payments"):
        void_invoice(assets, actor=ACTOR, code="inv-1")
    second = pay(assets, "140.00", method="card")
    assert second["invoice_status"] == "paid" and second["outstanding"] == "0.00"
    invoice = get_invoice(assets, "inv-1")
    assert invoice["status"] == "paid" and invoice["paid_cents"] == 24_000
    with raises_code(StateError, "invoice_not_issued"):  # paid takes no more
        pay(assets, "1.00")
    rows, total = list_payments(assets, "inv-1")
    assert total == 2 and rows[0]["amount"] == "100.00"
    with raises_code(NotFoundError, "invoice_not_found"):
        list_payments(assets, "nowhere")


def test_overdue_report_and_derived_status(assets: Store) -> None:
    issued_invoice(assets)  # due 2027-05-31, $240
    issued_invoice(assets, "inv-2")
    pay(assets, "240.00", invoice_code="inv-2")  # settled, never overdue
    report = overdue_report(assets, as_of="2027-05-31")  # due date itself: not overdue
    assert report["overdue_count"] == 0 and report["outstanding_cents"] == 0
    pay(assets, "40.00")  # partial payment on inv-1
    report = overdue_report(assets, as_of="2027-06-15")
    assert report["overdue_count"] == 1
    assert report["outstanding_cents"] == 20_000 and report["outstanding"] == "200.00"
    invoices = report["invoices"]
    assert isinstance(invoices, list) and invoices[0]["code"] == "inv-1"
    rows, total = list_invoices(assets, institution_code="astro-inst", page=Page(status="paid"))
    assert total == 1 and rows[0]["code"] == "inv-2"
    rows, total = list_invoices(assets, page=Page(search="inv-"))
    assert total == 2
    with pytest.raises(ValidationError):
        list_invoices(assets, page=Page(status="pending"))


def test_verify_invoices_reconciles(assets: Store) -> None:
    issued_invoice(assets, tax_rate_basis_points=1000)
    pay(assets, "100.00")
    report = verify_invoices(assets)
    assert report == {"ok": True, "invoices_checked": 1, "problems": []}
    # Manual surgery within the CHECK constraints: the stored subtotal no
    # longer equals the line sum and the tax no longer matches the rate.
    assets.conn.execute(
        "UPDATE invoices SET subtotal_cents = 100, total_cents = 2500 WHERE code = 'inv-1'"
    )
    report = verify_invoices(assets)
    assert report["ok"] is False
    problems = report["problems"]
    assert isinstance(problems, list) and problems[0]["invoice_code"] == "inv-1"
    joined = " ".join(problems[0]["problems"])  # type: ignore[arg-type]
    assert "sum of lines" in joined and "round-half-even tax" in joined


def test_verify_invoices_status_and_payment_mismatches(assets: Store) -> None:
    def issues() -> list[str]:
        problems = verify_invoices(assets)["problems"]
        assert isinstance(problems, list)
        return problems[0]["problems"]  # type: ignore[return-value]

    issued_invoice(assets)  # $240 issued
    pay(assets, "100.00")
    # Surgery: marked paid while $140 is still outstanding.
    assets.conn.execute("UPDATE invoices SET status = 'paid' WHERE code = 'inv-1'")
    assert any("status paid" in issue for issue in issues())
    # Surgery: fully paid but flipped back to issued, then overpaid by hand.
    assets.conn.execute("UPDATE invoices SET status = 'issued' WHERE code = 'inv-1'")
    pay(assets, "140.00")
    assets.conn.execute("UPDATE invoices SET status = 'issued' WHERE code = 'inv-1'")
    assert any("still issued" in issue for issue in issues())
    assets.conn.execute(
        "INSERT INTO invoice_payments(invoice_code, amount_cents, paid_on, method, "
        "actor, created_at) VALUES ('inv-1', 1, '2027-05-11', 'cash', 'ops', 't')"
    )
    assert any("exceed total" in issue for issue in issues())


def test_invoice_issues_total_mismatch() -> None:
    from astrovault.invoice_payments import _invoice_issues

    row = {
        "status": "draft",
        "tax_rate_basis_points": 0,
        "subtotal_cents": 100,
        "tax_cents": 0,
        "total_cents": 999,  # the CHECK constraint forbids this in the DB
        "lines_cents": 100,
        "paid_cents": 0,
    }
    assert _invoice_issues(row) == ["total 999 != subtotal + tax 100"]
