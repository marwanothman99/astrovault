"""CLI surface for allocation credits and invoicing (declarations only).

Partial answers exit 1 with the full payload: a failed credit or invoice
verification, and an overdue report with anything overdue.
"""

from __future__ import annotations

from typing import Any

from astrovault import credits, invoice_lines, invoice_payments, invoices
from astrovault.cli_common import (
    CODE,
    NOTES,
    Command,
    add_group,
    arg,
    choice,
    exit_if,
    exit_unless,
    int_arg,
    list_command,
    opt,
    paged_command,
    read_command,
    req,
    show_command,
    text_arg,
)
from astrovault.declarations import (
    CREDIT_KINDS,
    CREDIT_MANUAL_KINDS,
    INVOICE_LINE_KINDS,
    PAYMENT_METHODS,
)


def _verify(help_text: str, func: Any) -> Command:
    """A reconciliation report command: full payload, exit 1 when not ok."""
    return read_command(
        "verify",
        help_text,
        func,
        fields={},
        exit_code=exit_unless("ok"),
    )


def register_billing(subparsers: Any) -> None:
    _credits(subparsers)
    _invoices(subparsers)


def _credits(subparsers: Any) -> None:
    institution = req("--institution", "institution_code")
    add_group(
        subparsers,
        "credits",
        "institution allocation-credit accounts",
        Command(
            "open",
            "open a credit account for an institution",
            credits.open_credit_account,
            args=(institution,),
        ),
        read_command(
            "show",
            "show one institution's credit balance",
            credits.get_credit_account,
            args=(institution,),
            kind="row",
        ),
        paged_command("list", "list credit accounts", credits.list_credit_accounts),
        Command(
            "transact",
            "post a grant, purchase, adjustment, or expiry to the ledger",
            credits.post_credit_transaction,
            args=(
                institution,
                int_arg("--delta-minutes", required=True, dest="delta_minutes"),
                choice("--kind", CREDIT_MANUAL_KINDS, required=True),
                text_arg("--reference"),
                arg("--reason", default="", help="required for adjustments"),
            ),
        ),
        paged_command(
            "ledger",
            "list credit ledger entries, newest first",
            credits.list_credit_transactions,
            args=(
                opt("--institution", "institution_code"),
                choice("--kind", CREDIT_KINDS),
            ),
        ),
        _verify(
            "reconcile balances against the ledger (exit 1 on mismatch)", credits.verify_credits
        ),
        permission="billing",
    )


def _invoices(subparsers: Any) -> None:
    add_group(
        subparsers,
        "invoice",
        "institution invoices (USD)",
        Command(
            "create",
            "create a draft invoice",
            invoices.create_invoice,
            args=(
                CODE,
                req("--institution", "institution_code"),
                int_arg("--tax-rate-basis-points", dest="tax_rate_basis_points", default=0),
                NOTES,
            ),
        ),
        show_command("invoice", invoices.get_invoice),
        list_command(
            "invoices",
            invoices.list_invoices,
            extra_args=(opt("--institution", "institution_code"),),
        ),
        Command(
            "add-line",
            "add a quantity or minutes line to a draft invoice",
            invoice_lines.add_invoice_line,
            args=(
                arg("invoice_code", metavar="code"),
                req("--description"),
                arg("--kind", default="quantity", choices=INVOICE_LINE_KINDS, dest="line_kind"),
                int_arg("--quantity"),
                int_arg("--quantity-minutes", dest="quantity_minutes"),
                arg(
                    "--unit-price",
                    required=True,
                    dest="unit_price",
                    help="decimal USD; per unit, or per hour for minutes lines",
                ),
                int_arg("--source-allocation", dest="source_allocation_id"),
                opt("--source-run", "source_run_code"),
                opt("--source-program", "source_program_code"),
            ),
        ),
        paged_command(
            "lines",
            "list an invoice's lines",
            invoice_lines.list_invoice_lines,
            args=(arg("invoice_code", metavar="code"),),
        ),
        Command(
            "issue",
            "issue a draft invoice with a due date",
            invoices.issue_invoice,
            args=(
                CODE,
                req("--issued-on", "issued_on"),
                req("--due-on", "due_on"),
            ),
        ),
        Command(
            "void",
            "void an unpaid draft or issued invoice",
            invoices.void_invoice,
            args=(CODE,),
        ),
        Command(
            "pay",
            "record a payment against an issued invoice",
            invoice_payments.record_payment,
            args=(
                arg("invoice_code", metavar="code"),
                arg("--amount", required=True, help="decimal USD, exact cents"),
                req("--paid-on", "paid_on"),
                choice("--method", PAYMENT_METHODS, required=True),
                text_arg("--reference"),
            ),
        ),
        paged_command(
            "payments",
            "list an invoice's payments",
            invoice_payments.list_payments,
            args=(arg("invoice_code", metavar="code"),),
        ),
        read_command(
            "overdue",
            "issued invoices past due with money outstanding (exit 1 if any)",
            invoice_payments.overdue_report,
            args=(opt("--as-of", "as_of"),),
            exit_code=exit_if("overdue_count"),
        ),
        _verify(
            "reconcile totals, tax, and payments (exit 1 on problems)",
            invoice_payments.verify_invoices,
        ),
        permission="billing",
    )
