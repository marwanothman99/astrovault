"""CLI surface for peer review and time allocation (declarations only)."""

from __future__ import annotations

from typing import Any

from astrovault import allocations, reviews
from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault.vocab_registry import ALLOCATION_STATUSES, REVIEW_RECOMMENDATIONS


def register_allocation(subparsers: Any) -> None:
    cg.add_group(
        subparsers,
        "review",
        "proposal peer review",
        cmd.Command(
            "add",
            "review a submitted proposal",
            reviews.add_review,
            args=(
                ca.req("--proposal", "proposal_code"),
                ca.req("--reviewer", "reviewer_code"),
                ca.arg("--score", type=float, required=True),
                ca.choice("--recommendation", REVIEW_RECOMMENDATIONS, required=True),
                ca.text_arg("--comment"),
            ),
            permission="scheduling",
        ),
        cmd.paged_command(
            "list",
            "list reviews for a proposal",
            reviews.list_reviews,
            args=(ca.req("--proposal", "proposal_code"),),
        ),
    )
    cg.add_group(
        subparsers,
        "allocation",
        "telescope time allocation",
        cmd.Command(
            "award",
            "award telescope hours to an accepted proposal",
            allocations.award_allocation,
            args=(
                ca.req("--proposal", "proposal_code"),
                ca.telescope_arg(),
                ca.req("--hours", "allocated_hours"),
                ca.arg(
                    "--charge-credits",
                    action="store_true",
                    dest="charge_credits",
                    help="debit the PI institution's credit account",
                ),
                ca.arg(
                    "--allow-unfunded",
                    action="store_true",
                    dest="allow_unfunded",
                    help="award recorded unfunded when credits are short",
                ),
            ),
        ),
        cmd.paged_command(
            "list",
            "list allocations",
            allocations.list_allocations,
            args=(
                ca.opt("--proposal", "proposal_code"),
                ca.telescope_arg(required=False),
                ca.choice("--status", ALLOCATION_STATUSES),
            ),
        ),
        cmd.Command(
            "decline",
            "decline an awarded allocation",
            allocations.decline_allocation,
            args=(ca.arg("allocation_id", type=int),),
        ),
        cmd.Command(
            "expire",
            "expire an awarded allocation",
            allocations.expire_allocation,
            args=(ca.arg("allocation_id", type=int),),
        ),
        permission="scheduling",
    )
