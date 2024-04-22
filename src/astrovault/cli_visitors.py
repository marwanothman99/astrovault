"""CLI surface for visitor programs and bookings (declarations only)."""

from __future__ import annotations

from typing import Any

from astrovault import bookings, visitor_programs
from astrovault.cli_common import Command, add_group, arg, list_command, show_command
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
                arg("code"),
                arg("--site", required=True, dest="site_code"),
                arg("--name", required=True),
                arg("--kind", required=True, choices=PROGRAM_KINDS),
                arg("--starts-at", required=True, dest="starts_at"),
                arg("--ends-at", required=True, dest="ends_at"),
                arg("--capacity", type=int, required=True),
                arg(
                    "--ticket-price",
                    default="0",
                    dest="ticket_price",
                    help="decimal USD, exact cents (default free)",
                ),
                arg("--guide", default=None, dest="guide_code"),
                arg("--description", default=""),
            ),
            permission="scheduling",
        ),
        show_command("visitor program", visitor_programs.get_program),
        list_command(
            "visitor programs",
            visitor_programs.list_programs,
            extra_args=(
                arg("--site", default=None, dest="site_code"),
                arg("--kind", default=None, choices=PROGRAM_KINDS),
                arg("--guide", default=None, dest="guide_code"),
            ),
        ),
        Command(
            "status",
            "open, complete, or cancel a program (full is system-maintained)",
            visitor_programs.set_program_status,
            args=(
                arg("code"),
                arg("status", choices=PROGRAM_STATUSES),
                arg("--at", default=None, help="evaluation instant for completion"),
                arg(
                    "--override-reason",
                    default="",
                    dest="override_reason",
                    help="complete before the program ends, audited",
                ),
            ),
            permission="scheduling",
        ),
        Command(
            "report",
            "capacity, booking totals, revenue, and refunds for one program",
            visitor_programs.program_report,
            args=(arg("code"),),
            mutating=False,
            kind="report",
            permission="read",
        ),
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
                arg("code"),
                arg("--program", required=True, dest="program_code"),
                arg("--visitor-name", required=True, dest="visitor_name"),
                arg("--visitor-email", required=True, dest="visitor_email"),
                arg("--party-size", type=int, required=True, dest="party_size"),
                arg(
                    "--waitlist",
                    action="store_true",
                    help="join the waitlist when the party does not fit",
                ),
            ),
            permission="scheduling",
        ),
        show_command("booking", bookings.get_booking),
        list_command(
            "bookings",
            bookings.list_bookings,
            extra_args=(arg("--program", default=None, dest="program_code"),),
        ),
        Command(
            "cancel",
            "cancel a booking, refund it, and promote the waitlist",
            bookings.cancel_booking,
            args=(arg("code"),),
            permission="scheduling",
        ),
        Command(
            "check-in",
            "check in a confirmed booking (from 2h before the program starts)",
            bookings.check_in_booking,
            args=(arg("code"), arg("--at", default=None)),
            permission="scheduling",
        ),
        Command(
            "no-show",
            "mark a confirmed booking no-show after the program ends",
            bookings.mark_no_show,
            args=(arg("code"), arg("--at", default=None)),
            permission="scheduling",
        ),
    )
