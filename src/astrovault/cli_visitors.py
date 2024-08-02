"""CLI surface for visitor programs and bookings (declarations only)."""

from __future__ import annotations

from typing import Any

from astrovault import bookings, visitor_programs
from astrovault.cli_common import (
    CODE,
    DESCRIPTION,
    ENDS_AT,
    NAME,
    STARTS_AT,
    Command,
    add_group,
    arg,
    choice,
    int_arg,
    list_command,
    opt,
    read_command,
    req,
    show_command,
    site_arg,
)
from astrovault.declarations import PROGRAM_KINDS, PROGRAM_STATUSES


def register_visitors(subparsers: Any) -> None:
    add_group(
        subparsers,
        "program",
        "visitor and public programs",
        Command(
            "create",
            "create a draft visitor program",
            visitor_programs.create_program,
            args=(
                CODE,
                site_arg(),
                NAME,
                choice("--kind", PROGRAM_KINDS, required=True),
                STARTS_AT,
                ENDS_AT,
                int_arg("--capacity", required=True),
                arg(
                    "--ticket-price",
                    default="0",
                    dest="ticket_price",
                    help="decimal USD, exact cents (default free)",
                ),
                opt("--guide", "guide_code"),
                DESCRIPTION,
            ),
        ),
        show_command("visitor program", visitor_programs.get_program),
        list_command(
            "visitor programs",
            visitor_programs.list_programs,
            extra_args=(
                site_arg(required=False),
                choice("--kind", PROGRAM_KINDS),
                opt("--guide", "guide_code"),
            ),
        ),
        Command(
            "status",
            "open, complete, or cancel a program (full is system-maintained)",
            visitor_programs.set_program_status,
            args=(
                CODE,
                arg("status", choices=PROGRAM_STATUSES),
                arg("--at", default=None, help="evaluation instant for completion"),
                arg(
                    "--override-reason",
                    default="",
                    dest="override_reason",
                    help="complete before the program ends, audited",
                ),
            ),
        ),
        read_command(
            "report",
            "capacity, booking totals, revenue, and refunds for one program",
            visitor_programs.program_report,
            args=(CODE,),
        ),
        permission="scheduling",
    )
    add_group(
        subparsers,
        "booking",
        "visitor bookings",
        Command(
            "create",
            "book a party onto an open program",
            bookings.create_booking,
            args=(
                CODE,
                req("--program", "program_code"),
                req("--visitor-name", "visitor_name"),
                req("--visitor-email", "visitor_email"),
                int_arg("--party-size", required=True, dest="party_size"),
                arg(
                    "--waitlist",
                    action="store_true",
                    help="join the waitlist when the party does not fit",
                ),
            ),
        ),
        show_command("booking", bookings.get_booking),
        list_command(
            "bookings",
            bookings.list_bookings,
            extra_args=(opt("--program", "program_code"),),
        ),
        Command(
            "cancel",
            "cancel a booking, refund it, and promote the waitlist",
            bookings.cancel_booking,
            args=(CODE,),
        ),
        Command(
            "check-in",
            "check in a confirmed booking (from 2h before the program starts)",
            bookings.check_in_booking,
            args=(CODE, opt("--at")),
        ),
        Command(
            "no-show",
            "mark a confirmed booking no-show after the program ends",
            bookings.mark_no_show,
            args=(CODE, opt("--at")),
        ),
        permission="scheduling",
    )
