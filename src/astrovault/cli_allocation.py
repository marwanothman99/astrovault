"""CLI surface for peer review and time allocation."""

from __future__ import annotations

from typing import Any

from astrovault import allocations, reviews
from astrovault.declarations import ALLOCATION_STATUSES, REVIEW_RECOMMENDATIONS


def register_allocation(subparsers: Any) -> None:
    _reviews(subparsers)
    _allocations(subparsers)


def _reviews(subparsers: Any) -> None:
    group = subparsers.add_parser("review", help="proposal peer review").add_subparsers(
        dest="action", required=True
    )
    add = group.add_parser("add", help="review a submitted proposal")
    add.add_argument("--proposal", required=True, dest="proposal_code")
    add.add_argument("--reviewer", required=True, dest="reviewer_code")
    add.add_argument("--score", type=float, required=True)
    add.add_argument("--recommendation", required=True, choices=REVIEW_RECOMMENDATIONS)
    add.add_argument("--comment", default="")
    add.set_defaults(
        mutating=True,
        handler=lambda store, a: (
            reviews.add_review(
                store,
                actor=a.actor,
                proposal_code=a.proposal_code,
                reviewer_code=a.reviewer_code,
                score=a.score,
                recommendation=a.recommendation,
                comment=a.comment,
            ),
            "row",
        ),
    )
    listing = group.add_parser("list", help="list reviews for a proposal")
    listing.add_argument("--proposal", required=True, dest="proposal_code")
    listing.add_argument("--limit", type=int, default=100)
    listing.add_argument("--offset", type=int, default=0)
    listing.set_defaults(
        mutating=False,
        handler=lambda store, a: (
            reviews.list_reviews(store, a.proposal_code, limit=a.limit, offset=a.offset),
            "rows",
        ),
    )


def _allocations(subparsers: Any) -> None:
    group = subparsers.add_parser("allocation", help="telescope time allocation").add_subparsers(
        dest="action", required=True
    )
    award = group.add_parser("award", help="award telescope hours to an accepted proposal")
    award.add_argument("--proposal", required=True, dest="proposal_code")
    award.add_argument("--telescope", required=True, dest="telescope_code")
    award.add_argument("--hours", type=float, required=True, dest="allocated_hours")
    award.set_defaults(
        mutating=True,
        handler=lambda store, a: (
            allocations.award_allocation(
                store,
                actor=a.actor,
                proposal_code=a.proposal_code,
                telescope_code=a.telescope_code,
                allocated_hours=a.allocated_hours,
            ),
            "row",
        ),
    )
    listing = group.add_parser("list", help="list allocations")
    listing.add_argument("--proposal", default=None, dest="proposal_code")
    listing.add_argument("--telescope", default=None, dest="telescope_code")
    listing.add_argument("--status", default=None, choices=ALLOCATION_STATUSES)
    listing.add_argument("--limit", type=int, default=100)
    listing.add_argument("--offset", type=int, default=0)
    listing.set_defaults(
        mutating=False,
        handler=lambda store, a: (
            allocations.list_allocations(
                store,
                proposal_code=a.proposal_code,
                telescope_code=a.telescope_code,
                status=a.status,
                limit=a.limit,
                offset=a.offset,
            ),
            "rows",
        ),
    )
    for action, func in (
        ("decline", allocations.decline_allocation),
        ("expire", allocations.expire_allocation),
    ):
        command = group.add_parser(action, help=f"{action} an awarded allocation")
        command.add_argument("allocation_id", type=int)
        command.set_defaults(
            mutating=True,
            handler=lambda store, a, func=func: (
                func(store, actor=a.actor, allocation_id=a.allocation_id),
                "row",
            ),
        )
