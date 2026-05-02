"""CLI surface for visitor programs and bookings (declarations only)."""

from __future__ import annotations

from typing import Any

from astrovault import bookings, visitor_programs
from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault.vocab_operations import PROGRAM_KINDS, PROGRAM_STATUSES


def register_visitors(subparsers: Any) -> None:
    cg.add_group(
        subparsers,
        "program",
        "visitor and public programs",
        cmd.Command(
            "create",
            "create a draft visitor program",
            visitor_programs.create_program,
            args=(
                ca.CODE,
                ca.site_arg(),
                ca.NAME,
                ca.choice("--kind", PROGRAM_KINDS, required=True),
                ca.STARTS_AT,
                ca.ENDS_AT,
                ca.int_arg("--capacity", required=True),
                ca.arg(
                    "--ticket-price",
                    default="0",
                    dest="ticket_price",
                    help="decimal USD, exact cents (default free)",
                ),
                ca.opt("--guide", "guide_code"),
                ca.DESCRIPTION,
            ),
        ),
        cmd.show_command("visitor program", visitor_programs.get_program),
        cmd.list_command(
            "visitor programs",
            visitor_programs.list_programs,
            extra_args=(
                ca.site_arg(required=False),
                ca.choice("--kind", PROGRAM_KINDS),
                ca.opt("--guide", "guide_code"),
            ),
        ),
        cmd.Command(
            "status",
            "open, complete, or cancel a program (full is system-maintained)",
            visitor_programs.set_program_status,
            args=(
                ca.CODE,
                ca.arg("status", choices=PROGRAM_STATUSES),
                ca.arg("--at", default=None, help="evaluation instant for completion"),
                ca.arg(
                    "--override-reason",
                    default="",
                    dest="override_reason",
                    help="complete before the program ends, audited",
                ),
            ),
        ),
        cmd.read_command(
            "report",
            "capacity, booking totals, revenue, and refunds for one program",
            visitor_programs.program_report,
            args=(ca.CODE,),
        ),
        permission="scheduling",
    )
    cg.add_group(
        subparsers,
        "booking",
        "visitor bookings",
        cmd.Command(
            "create",
            "book a party onto an open program",
            bookings.create_booking,
            args=(
                ca.CODE,
                ca.req("--program", "program_code"),
                ca.req("--visitor-name", "visitor_name"),
                ca.req("--visitor-email", "visitor_email"),
                ca.int_arg("--party-size", required=True, dest="party_size"),
                ca.arg(
                    "--waitlist",
                    action="store_true",
                    help="join the waitlist when the party does not fit",
                ),
            ),
        ),
        cmd.show_command("booking", bookings.get_booking),
        cmd.list_command(
            "bookings", bookings.list_bookings, extra_args=(ca.opt("--program", "program_code"),)
        ),
        cmd.Command(
            "cancel",
            "cancel a booking, refund it, and promote the waitlist",
            bookings.cancel_booking,
            args=(ca.CODE,),
        ),
        cmd.Command(
            "check-in",
            "check in a confirmed booking (from 2h before the program starts)",
            bookings.check_in_booking,
            args=(ca.CODE, ca.opt("--at")),
        ),
        cmd.Command(
            "no-show",
            "mark a confirmed booking no-show after the program ends",
            bookings.mark_no_show,
            args=(ca.CODE, ca.opt("--at")),
        ),
        permission="scheduling",
    )
