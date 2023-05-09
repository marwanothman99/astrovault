"""CLI surface for observing cycles and proposals."""

from __future__ import annotations

from typing import Any

from astrovault import cycles, proposals
from astrovault.cli_common import add_list_command, add_show_command, add_status_command
from astrovault.declarations import CYCLE_STATUSES, SCIENCE_CATEGORIES
from astrovault.proposals import DECISIONS


def register_proposals(subparsers: Any) -> None:
    _cycles(subparsers)
    _proposals(subparsers)


def _cycles(subparsers: Any) -> None:
    group = subparsers.add_parser("cycle", help="observing cycles").add_subparsers(
        dest="action", required=True
    )
    create = group.add_parser("create", help="register an observing cycle")
    create.add_argument("code")
    create.add_argument("--name", required=True)
    create.add_argument("--starts-on", required=True, dest="starts_on")
    create.add_argument("--ends-on", required=True, dest="ends_on")
    create.add_argument("--min-reviews", type=int, default=2, dest="min_reviews")
    create.add_argument(
        "--max-requested-hours", type=float, required=True, dest="max_requested_hours"
    )
    create.set_defaults(
        mutating=True,
        handler=lambda store, a: (
            cycles.create_cycle(
                store,
                actor=a.actor,
                code=a.code,
                name=a.name,
                starts_on=a.starts_on,
                ends_on=a.ends_on,
                min_reviews=a.min_reviews,
                max_requested_hours=a.max_requested_hours,
            ),
            "row",
        ),
    )
    add_show_command(group, "cycle", cycles.get_cycle)
    add_list_command(
        group,
        "cycles",
        lambda store, a: (
            cycles.list_cycles(
                store, status=a.status, search=a.search, limit=a.limit, offset=a.offset
            ),
            "rows",
        ),
    )
    add_status_command(group, "cycle", CYCLE_STATUSES, cycles.set_cycle_status)


def _proposals(subparsers: Any) -> None:
    group = subparsers.add_parser("proposal", help="observing proposals").add_subparsers(
        dest="action", required=True
    )
    create = group.add_parser("create", help="draft a proposal")
    create.add_argument("code")
    create.add_argument("--cycle", required=True, dest="cycle_code")
    create.add_argument("--pi", required=True, dest="pi_code")
    create.add_argument("--title", required=True)
    create.add_argument("--abstract", default="")
    create.add_argument("--science-category", required=True, choices=SCIENCE_CATEGORIES)
    create.add_argument("--requested-hours", type=float, required=True, dest="requested_hours")
    create.set_defaults(
        mutating=True,
        handler=lambda store, a: (
            proposals.create_proposal(
                store,
                actor=a.actor,
                code=a.code,
                cycle_code=a.cycle_code,
                pi_code=a.pi_code,
                title=a.title,
                abstract=a.abstract,
                science_category=a.science_category,
                requested_hours=a.requested_hours,
            ),
            "row",
        ),
    )
    add_show_command(group, "proposal", proposals.get_proposal)
    listing = add_list_command(
        group,
        "proposals",
        lambda store, a: (
            proposals.list_proposals(
                store,
                status=a.status,
                cycle_code=a.cycle_code,
                pi_code=a.pi_code,
                search=a.search,
                limit=a.limit,
                offset=a.offset,
            ),
            "rows",
        ),
    )
    listing.add_argument("--cycle", default=None, dest="cycle_code")
    listing.add_argument("--pi", default=None, dest="pi_code")
    submit = group.add_parser("submit", help="submit a draft proposal")
    submit.add_argument("code")
    submit.set_defaults(
        mutating=True,
        handler=lambda store, a: (
            proposals.submit_proposal(store, actor=a.actor, code=a.code),
            "row",
        ),
    )
    withdraw = group.add_parser("withdraw", help="withdraw a proposal")
    withdraw.add_argument("code")
    withdraw.set_defaults(
        mutating=True,
        handler=lambda store, a: (
            proposals.withdraw_proposal(store, actor=a.actor, code=a.code),
            "row",
        ),
    )
    decide = group.add_parser("decide", help="accept or reject a reviewed proposal")
    decide.add_argument("code")
    decide.add_argument("decision", choices=DECISIONS)
    decide.set_defaults(
        mutating=True,
        handler=lambda store, a: (
            proposals.decide_proposal(store, actor=a.actor, code=a.code, decision=a.decision),
            "row",
        ),
    )
    add_co = group.add_parser("add-co-investigator", help="add a co-investigator to a draft")
    add_co.add_argument("code")
    add_co.add_argument("--investigator", required=True, dest="investigator_code")
    add_co.set_defaults(
        mutating=True,
        handler=lambda store, a: (
            proposals.add_co_investigator(
                store, actor=a.actor, proposal_code=a.code, investigator_code=a.investigator_code
            ),
            "row",
        ),
    )
    list_co = group.add_parser("list-co-investigators", help="list a proposal's co-investigators")
    list_co.add_argument("code")
    list_co.set_defaults(
        mutating=False,
        handler=lambda store, a: (proposals.list_co_investigators(store, a.code), "rows"),
    )
