"""CLI surface for observing cycles and proposals (declarations only)."""

from __future__ import annotations

from typing import Any

from astrovault import cycles, proposals
from astrovault.cli_common import (
    Command,
    add_group,
    arg,
    list_command,
    show_command,
    status_command,
)
from astrovault.declarations import CYCLE_STATUSES, SCIENCE_CATEGORIES
from astrovault.proposals import DECISIONS


def register_proposals(subparsers: Any) -> None:
    add_group(
        subparsers,
        "cycle",
        "observing cycles",
        Command(
            "create",
            "register an observing cycle",
            cycles.create_cycle,
            args=(
                arg("code"),
                arg("--name", required=True),
                arg("--starts-on", required=True, dest="starts_on"),
                arg("--ends-on", required=True, dest="ends_on"),
                arg("--min-reviews", type=int, default=2, dest="min_reviews"),
                arg("--max-requested-hours", type=float, required=True, dest="max_requested_hours"),
            ),
        ),
        show_command("cycle", cycles.get_cycle),
        list_command("cycles", cycles.list_cycles),
        status_command("cycle", CYCLE_STATUSES, cycles.set_cycle_status),
    )
    add_group(
        subparsers,
        "proposal",
        "observing proposals",
        Command(
            "create",
            "draft a proposal",
            proposals.create_proposal,
            args=(
                arg("code"),
                arg("--cycle", required=True, dest="cycle_code"),
                arg("--pi", required=True, dest="pi_code"),
                arg("--title", required=True),
                arg("--abstract", default=""),
                arg(
                    "--science-category",
                    required=True,
                    choices=SCIENCE_CATEGORIES,
                    dest="science_category",
                ),
                arg("--requested-hours", type=float, required=True, dest="requested_hours"),
            ),
        ),
        show_command("proposal", proposals.get_proposal),
        list_command(
            "proposals",
            proposals.list_proposals,
            extra_args=(
                arg("--cycle", default=None, dest="cycle_code"),
                arg("--pi", default=None, dest="pi_code"),
            ),
            fields={"cycle_code": "cycle_code", "pi_code": "pi_code"},
        ),
        Command(
            "submit", "submit a draft proposal", proposals.submit_proposal, args=(arg("code"),)
        ),
        Command(
            "withdraw", "withdraw a proposal", proposals.withdraw_proposal, args=(arg("code"),)
        ),
        Command(
            "decide",
            "accept or reject a reviewed proposal",
            proposals.decide_proposal,
            args=(arg("code"), arg("decision", choices=DECISIONS)),
        ),
        Command(
            "add-co-investigator",
            "add a co-investigator to a draft",
            proposals.add_co_investigator,
            args=(arg("code"), arg("--investigator", required=True, dest="investigator_code")),
            fields={"proposal_code": "code", "investigator_code": "investigator_code"},
        ),
        Command(
            "list-co-investigators",
            "list a proposal's co-investigators",
            proposals.list_co_investigators,
            args=(arg("code"),),
            fields={"proposal_code": "code"},
            mutating=False,
            kind="rows",
        ),
    )
