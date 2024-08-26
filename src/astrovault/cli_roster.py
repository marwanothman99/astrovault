"""CLI surface for swaps and the on-call rota (declarations only).

Swap approval is segregated: the deciding actor must differ from the
requester. On-call queries are partial answers — the payload prints in
full and the exit code is 1 while nobody covers the site.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_common as cc
from astrovault import oncall, shift_swaps


def register_roster(subparsers: Any) -> None:
    _swaps(subparsers)
    _oncall(subparsers)


def _swaps(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "swap",
        "shift swap requests",
        cc.mutate(
            "request",
            "request handing a scheduled shift to another staff member",
            shift_swaps.request_swap,
            (
                cc.CODE,
                cc.req("--shift", "shift_code"),
                cc.req("--requested-by", "requested_by"),
                cc.req("--replacement", "replacement_staff_code"),
                cc.REASON,
            ),
        ),
        cc.mutate(
            "approve",
            "approve a swap (actor must differ from requester; rechecked)",
            shift_swaps.approve_swap,
            (cc.CODE,),
        ),
        cc.mutate(
            "reject",
            "reject a swap with a reason (actor must differ from requester)",
            shift_swaps.reject_swap,
            (cc.CODE, cc.req("--reason")),
        ),
        cc.mutate(
            "cancel",
            "cancel your own pending swap request",
            shift_swaps.cancel_swap,
            (cc.CODE,),
        ),
        cc.show_command("swap request", shift_swaps.get_swap),
        cc.list_command(
            "swap requests",
            shift_swaps.list_swaps,
            extra_args=(
                cc.opt("--shift", "shift_code"),
                cc.opt("--requested-by", "requested_by"),
                cc.opt("--replacement", "replacement_staff_code"),
            ),
        ),
        permission="scheduling",
    )


def _oncall(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "oncall",
        "on-call rota queries",
        cc.read_command(
            "at",
            "who is on call at a site (exit 1 if nobody)",
            oncall.on_call_at,
            (cc.site_arg(), cc.opt("--at")),
            exit_code=cc.exit_unless("covered"),
        ),
        cc.read_command(
            "next",
            "next on-call shift at a site (exit 1 if none rostered)",
            oncall.next_on_call,
            (cc.site_arg(), cc.opt("--at")),
            exit_code=cc.exit_unless("found"),
        ),
        cc.read_command(
            "gaps",
            "on-call coverage gaps over a range (exit 1 on any gap)",
            oncall.coverage_gaps,
            (cc.site_arg(), cc.req("--from", "starts_at"), cc.req("--to", "ends_at")),
            exit_code=cc.exit_unless("fully_covered"),
        ),
    )
