"""CLI surface for peer review and time allocation (declarations only)."""

from __future__ import annotations

from typing import Any

from astrovault import allocations, reviews
from astrovault.cli_common import (
    Command,
    add_group,
    arg,
    choice,
    opt,
    paged_command,
    req,
    telescope_arg,
    text_arg,
)
from astrovault.declarations_registry import (
    ALLOCATION_STATUSES,
    REVIEW_RECOMMENDATIONS,
)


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
                req("--proposal", "proposal_code"),
                req("--reviewer", "reviewer_code"),
                arg("--score", type=float, required=True),
                choice("--recommendation", REVIEW_RECOMMENDATIONS, required=True),
                text_arg("--comment"),
            ),
            permission="scheduling",
        ),
        paged_command(
            "list",
            "list reviews for a proposal",
            reviews.list_reviews,
            args=(req("--proposal", "proposal_code"),),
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
                req("--proposal", "proposal_code"),
                telescope_arg(),
                req("--hours", "allocated_hours"),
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
        ),
        paged_command(
            "list",
            "list allocations",
            allocations.list_allocations,
            args=(
                opt("--proposal", "proposal_code"),
                telescope_arg(required=False),
                choice("--status", ALLOCATION_STATUSES),
            ),
        ),
        Command(
            "decline",
            "decline an awarded allocation",
            allocations.decline_allocation,
            args=(arg("allocation_id", type=int),),
        ),
        Command(
            "expire",
            "expire an awarded allocation",
            allocations.expire_allocation,
            args=(arg("allocation_id", type=int),),
        ),
        permission="scheduling",
    )
