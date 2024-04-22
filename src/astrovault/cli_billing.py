"""CLI surface for allocation credits and invoicing (declarations only).

Partial answers exit 1 with the full payload: a failed credit or invoice
verification, and an overdue report with anything overdue.
"""

from __future__ import annotations

from typing import Any

from astrovault import credits, invoice_lines, invoice_payments, invoices
from astrovault.cli_common import (
    Command,
    add_group,
    arg,
    exit_if,
    exit_unless,
    list_command,
    paged_command,
    show_command,
)
from astrovault.declarations import (
    CREDIT_KINDS,
    CREDIT_MANUAL_KINDS,
    INVOICE_LINE_KINDS,
    PAYMENT_METHODS,
)


def _verify(help_text: str, func: Any) -> Command:
    """A reconciliation report command: full payload, exit 1 when not ok."""
    return Command(
        "verify",
        help_text,
        func,
        fields={},
        mutating=False,
        kind="report",
        exit_code=exit_unless("ok"),
        permission="read",
    )


def register_billing(subparsers: Any) -> None:
    _credits(subparsers)
    _invoices(subparsers)


def _credits(subparsers: Any) -> None:
    institution = arg("--institution", required=True, dest="institution_code")
    add_group(
        subparsers,
        "credits",
        "institution allocation-credit accounts",
        Command(
            "open",
            "open a credit account for an institution",
            credits.open_credit_account,
            args=(institution,),
            permission="billing",
        ),
        Command(
            "show",
            "show one institution's credit balance",
            credits.get_credit_account,
            args=(institution,),
            mutating=False,
            permission="read",
        ),
        paged_command("list", "list credit accounts", credits.list_credit_accounts),
        Command(
            "transact",
            "post a grant, purchase, adjustment, or expiry to the ledger",
            credits.post_credit_transaction,
            args=(
                institution,
                arg("--delta-minutes", type=int, required=True, dest="delta_minutes"),
                arg("--kind", required=True, choices=CREDIT_MANUAL_KINDS),
                arg("--reference", default=""),
                arg("--reason", default="", help="required for adjustments"),
            ),
            permission="billing",
        ),
        paged_command(
            "ledger",
            "list credit ledger entries, newest first",
            credits.list_credit_transactions,
            args=(
                arg("--institution", default=None, dest="institution_code"),
                arg("--kind", default=None, choices=CREDIT_KINDS),
            ),
        ),
        _verify(
            "reconcile balances against the ledger (exit 1 on mismatch)", credits.verify_credits
        ),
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
                arg("code"),
                arg("--institution", required=True, dest="institution_code"),
                arg("--tax-rate-basis-points", type=int, default=0, dest="tax_rate_basis_points"),
                arg("--notes", default=""),
            ),
            permission="billing",
        ),
        show_command("invoice", invoices.get_invoice),
        list_command(
            "invoices",
            invoices.list_invoices,
            extra_args=(arg("--institution", default=None, dest="institution_code"),),
        ),
        Command(
            "add-line",
            "add a quantity or minutes line to a draft invoice",
            invoice_lines.add_invoice_line,
            args=(
                arg("invoice_code", metavar="code"),
                arg("--description", required=True),
                arg("--kind", default="quantity", choices=INVOICE_LINE_KINDS, dest="line_kind"),
                arg("--quantity", type=int, default=None),
                arg("--quantity-minutes", type=int, default=None, dest="quantity_minutes"),
                arg(
                    "--unit-price",
                    required=True,
                    dest="unit_price",
                    help="decimal USD; per unit, or per hour for minutes lines",
                ),
                arg("--source-allocation", type=int, default=None, dest="source_allocation_id"),
                arg("--source-run", default=None, dest="source_run_code"),
                arg("--source-program", default=None, dest="source_program_code"),
            ),
            permission="billing",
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
                arg("code"),
                arg("--issued-on", required=True, dest="issued_on"),
                arg("--due-on", required=True, dest="due_on"),
            ),
            permission="billing",
        ),
        Command(
            "void",
            "void an unpaid draft or issued invoice",
            invoices.void_invoice,
            args=(arg("code"),),
            permission="billing",
        ),
        Command(
            "pay",
            "record a payment against an issued invoice",
            invoice_payments.record_payment,
            args=(
                arg("invoice_code", metavar="code"),
                arg("--amount", required=True, help="decimal USD, exact cents"),
                arg("--paid-on", required=True, dest="paid_on"),
                arg("--method", required=True, choices=PAYMENT_METHODS),
                arg("--reference", default=""),
            ),
            permission="billing",
        ),
        paged_command(
            "payments",
            "list an invoice's payments",
            invoice_payments.list_payments,
            args=(arg("invoice_code", metavar="code"),),
        ),
        Command(
            "overdue",
            "issued invoices past due with money outstanding (exit 1 if any)",
            invoice_payments.overdue_report,
            args=(arg("--as-of", default=None, dest="as_of"),),
            mutating=False,
            kind="report",
            exit_code=exit_if("overdue_count"),
            permission="read",
        ),
        _verify(
            "reconcile totals, tax, and payments (exit 1 on problems)",
            invoice_payments.verify_invoices,
        ),
    )
