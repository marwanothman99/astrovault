"""CLI surface for peer review and time allocation (declarations only)."""

from __future__ import annotations

from typing import Any

from astrovault import allocations, reviews
from astrovault.cli_common import Command, add_group, arg, paged_command
from astrovault.declarations import ALLOCATION_STATUSES, REVIEW_RECOMMENDATIONS


def register_allocation(subparsers: Any) -> None:
    add_group(
        subparsers,
        "review",
        "proposal peer review",
        Command(
            "add",
            "review a submitted proposal",
            reviews.add_review,
            args=(
                arg("--proposal", required=True, dest="proposal_code"),
                arg("--reviewer", required=True, dest="reviewer_code"),
                arg("--score", type=float, required=True),
                arg("--recommendation", required=True, choices=REVIEW_RECOMMENDATIONS),
                arg("--comment", default=""),
            ),
            permission="scheduling",
        ),
        paged_command(
            "list",
            "list reviews for a proposal",
            reviews.list_reviews,
            args=(arg("--proposal", required=True, dest="proposal_code"),),
        ),
    )
    add_group(
        subparsers,
        "allocation",
        "telescope time allocation",
        Command(
            "award",
            "award telescope hours to an accepted proposal",
            allocations.award_allocation,
            args=(
                arg("--proposal", required=True, dest="proposal_code"),
                arg("--telescope", required=True, dest="telescope_code"),
                arg("--hours", required=True, dest="allocated_hours"),
                arg(
                    "--charge-credits",
                    action="store_true",
                    dest="charge_credits",
                    help="debit the PI institution's credit account",
                ),
                arg(
                    "--allow-unfunded",
                    action="store_true",
                    dest="allow_unfunded",
                    help="award recorded unfunded when credits are short",
                ),
            ),
            permission="scheduling",
        ),
        paged_command(
            "list",
            "list allocations",
            allocations.list_allocations,
            args=(
                arg("--proposal", default=None, dest="proposal_code"),
                arg("--telescope", default=None, dest="telescope_code"),
                arg("--status", default=None, choices=ALLOCATION_STATUSES),
            ),
        ),
        Command(
            "decline",
            "decline an awarded allocation",
            allocations.decline_allocation,
            args=(arg("allocation_id", type=int),),
            permission="scheduling",
        ),
        Command(
            "expire",
            "expire an awarded allocation",
            allocations.expire_allocation,
            args=(arg("allocation_id", type=int),),
            permission="scheduling",
        ),
    )
