"""CLI surface for allocation credits and invoicing (declarations only).

Partial answers exit 1 with the full payload: a failed credit or invoice
verification, and an overdue report with anything overdue.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import credits, invoice_lines, invoice_payments, invoices
from astrovault import vocab_operations as vo


def _verify(help_text: str, func: Any) -> cmd.Command:
    """A reconciliation report command: full payload, exit 1 when not ok."""
    return cmd.read_command("verify", help_text, func, exit_code=cmd.exit_unless("ok"))


def register_billing(subparsers: Any) -> None:
    _credits(subparsers)
    _invoices(subparsers)


def _credits(subparsers: Any) -> None:
    institution = ca.req("--institution", "institution_code")
    cg.billing_group(
        subparsers,
        "credits",
        "institution allocation-credit accounts",
        cmd.Command(
            "open",
            "open a credit account for an institution",
            credits.open_credit_account,
            args=(institution,),
        ),
        cmd.row_command(
            "show",
            "show one institution's credit balance",
            credits.get_credit_account,
            args=(institution,),
        ),
        cmd.paged_command("list", "list credit accounts", credits.list_credit_accounts),
        cmd.Command(
            "transact",
            "post a grant, purchase, adjustment, or expiry to the ledger",
            credits.post_credit_transaction,
            args=(
                institution,
                ca.int_arg("--delta-minutes", required=True, dest="delta_minutes"),
                ca.choice("--kind", vo.CREDIT_MANUAL_KINDS, required=True),
                ca.text_arg("--reference"),
                ca.arg("--reason", default="", help="required for adjustments"),
            ),
        ),
        cmd.paged_command(
            "ledger",
            "list credit ledger entries, newest first",
            credits.list_credit_transactions,
            args=(
                ca.opt("--institution", "institution_code"),
                ca.choice("--kind", vo.CREDIT_KINDS),
            ),
        ),
        _verify(
            "reconcile balances against the ledger (exit 1 on mismatch)", credits.verify_credits
        ),
    )


def _invoices(subparsers: Any) -> None:
    cg.billing_group(
        subparsers,
        "invoice",
        "institution invoices (USD)",
        cmd.Command(
            "create",
            "create a draft invoice",
            invoices.create_invoice,
            args=(
                ca.CODE,
                ca.req("--institution", "institution_code"),
                ca.int_arg("--tax-rate-basis-points", dest="tax_rate_basis_points", default=0),
                ca.NOTES,
            ),
        ),
        cmd.show_command("invoice", invoices.get_invoice),
        cmd.list_command(
            "invoices",
            invoices.list_invoices,
            extra_args=(ca.opt("--institution", "institution_code"),),
        ),
        cmd.Command(
            "add-line",
            "add a quantity or minutes line to a draft invoice",
            invoice_lines.add_invoice_line,
            args=(
                ca.arg("invoice_code", metavar="code"),
                ca.req("--description"),
                ca.arg(
                    "--kind", default="quantity", choices=vo.INVOICE_LINE_KINDS, dest="line_kind"
                ),
                ca.int_arg("--quantity"),
                ca.int_arg("--quantity-minutes", dest="quantity_minutes"),
                ca.arg(
                    "--unit-price",
                    required=True,
                    dest="unit_price",
                    help="decimal USD; per unit, or per hour for minutes lines",
                ),
                ca.int_arg("--source-allocation", dest="source_allocation_id"),
                ca.opt("--source-run", "source_run_code"),
                ca.opt("--source-program", "source_program_code"),
            ),
        ),
        cmd.paged_command(
            "lines",
            "list an invoice's lines",
            invoice_lines.list_invoice_lines,
            args=(ca.arg("invoice_code", metavar="code"),),
        ),
        cmd.Command(
            "issue",
            "issue a draft invoice with a due date",
            invoices.issue_invoice,
            args=(ca.CODE, ca.req("--issued-on", "issued_on"), ca.req("--due-on", "due_on")),
        ),
        cmd.Command(
            "void", "void an unpaid draft or issued invoice", invoices.void_invoice, args=(ca.CODE,)
        ),
        cmd.Command(
            "pay",
            "record a payment against an issued invoice",
            invoice_payments.record_payment,
            args=(
                ca.arg("invoice_code", metavar="code"),
                ca.arg("--amount", required=True, help="decimal USD, exact cents"),
                ca.req("--paid-on", "paid_on"),
                ca.choice("--method", vo.PAYMENT_METHODS, required=True),
                ca.text_arg("--reference"),
            ),
        ),
        cmd.paged_command(
            "payments",
            "list an invoice's payments",
            invoice_payments.list_payments,
            args=(ca.arg("invoice_code", metavar="code"),),
        ),
        cmd.read_command(
            "overdue",
            "issued invoices past due with money outstanding (exit 1 if any)",
            invoice_payments.overdue_report,
            args=(ca.opt("--as-of", "as_of"),),
            exit_code=cmd.exit_if("overdue_count"),
        ),
        _verify(
            "reconcile totals, tax, and payments (exit 1 on problems)",
            invoice_payments.verify_invoices,
        ),
    )
