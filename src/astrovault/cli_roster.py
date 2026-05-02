"""CLI surface for swaps and the on-call rota (declarations only).

Swap approval is segregated: the deciding actor must differ from the
requester. On-call queries are partial answers — the payload prints in
full and the exit code is 1 while nobody covers the site.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import oncall, shift_swaps


def register_roster(subparsers: Any) -> None:
    _swaps(subparsers)
    _oncall(subparsers)


def _swaps(subparsers: Any) -> None:
    cg.scheduling_group(
        subparsers,
        "swap",
        "shift swap requests",
        cmd.mutate(
            "request",
            "request handing a scheduled shift to another staff member",
            shift_swaps.request_swap,
            (
                ca.CODE,
                ca.req("--shift", "shift_code"),
                ca.req("--requested-by", "requested_by"),
                ca.req("--replacement", "replacement_staff_code"),
                ca.REASON,
            ),
        ),
        cmd.mutate(
            "approve",
            "approve a swap (actor must differ from requester; rechecked)",
            shift_swaps.approve_swap,
            (ca.CODE,),
        ),
        cmd.mutate(
            "reject",
            "reject a swap with a reason (actor must differ from requester)",
            shift_swaps.reject_swap,
            (ca.CODE, ca.req("--reason")),
        ),
        cmd.mutate(
            "cancel", "cancel your own pending swap request", shift_swaps.cancel_swap, (ca.CODE,)
        ),
        cmd.show_command("swap request", shift_swaps.get_swap),
        cmd.list_command(
            "swap requests",
            shift_swaps.list_swaps,
            extra_args=(
                ca.opt("--shift", "shift_code"),
                ca.opt("--requested-by", "requested_by"),
                ca.opt("--replacement", "replacement_staff_code"),
            ),
        ),
    )


def _oncall(subparsers: Any) -> None:
    cg.add_group(
        subparsers,
        "oncall",
        "on-call rota queries",
        cmd.read_command(
            "at",
            "who is on call at a site (exit 1 if nobody)",
            oncall.on_call_at,
            (ca.site_arg(), ca.opt("--at")),
            exit_code=cmd.exit_unless("covered"),
        ),
        cmd.read_command(
            "next",
            "next on-call shift at a site (exit 1 if none rostered)",
            oncall.next_on_call,
            (ca.site_arg(), ca.opt("--at")),
            exit_code=cmd.exit_unless("found"),
        ),
        cmd.read_command(
            "gaps",
            "on-call coverage gaps over a range (exit 1 on any gap)",
            oncall.coverage_gaps,
            (ca.site_arg(), ca.req("--from", "starts_at"), ca.req("--to", "ends_at")),
            exit_code=cmd.exit_unless("fully_covered"),
        ),
    )
