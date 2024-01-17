"""CLI surface for observing cycles and proposals (declarations only)."""

from __future__ import annotations

from typing import Any

from astrovault import cli_common as cc
from astrovault import cycles, proposals
from astrovault.declarations import CYCLE_STATUSES, SCIENCE_CATEGORIES
from astrovault.proposals import DECISIONS


def register_proposals(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "cycle",
        "observing cycles",
        cc.Command(
            "create",
            "register an observing cycle",
            cycles.create_cycle,
            args=(
                cc.arg("code"),
                cc.arg("--name", required=True),
                cc.arg("--starts-on", required=True, dest="starts_on"),
                cc.arg("--ends-on", required=True, dest="ends_on"),
                cc.arg("--min-reviews", type=int, default=2, dest="min_reviews"),
                cc.arg("--max-requested-hours", required=True, dest="max_requested_hours"),
            ),
            permission="scheduling",
        ),
        cc.show_command("cycle", cycles.get_cycle),
        cc.list_command("cycles", cycles.list_cycles),
        cc.status_command("cycle", CYCLE_STATUSES, cycles.set_cycle_status, "scheduling"),
    )
    cc.add_group(
        subparsers,
        "proposal",
        "observing proposals",
        cc.Command(
            "create",
            "draft a proposal",
            proposals.create_proposal,
            args=(
                cc.arg("code"),
                cc.arg("--cycle", required=True, dest="cycle_code"),
                cc.arg("--pi", required=True, dest="pi_code"),
                cc.arg("--title", required=True),
                cc.arg("--abstract", default=""),
                cc.arg(
                    "--science-category",
                    required=True,
                    choices=SCIENCE_CATEGORIES,
                    dest="science_category",
                ),
                cc.arg("--requested-hours", required=True, dest="requested_hours"),
            ),
            permission="scheduling",
        ),
        cc.show_command("proposal", proposals.get_proposal),
        cc.list_command(
            "proposals",
            proposals.list_proposals,
            extra_args=(
                cc.arg("--cycle", default=None, dest="cycle_code"),
                cc.arg("--pi", default=None, dest="pi_code"),
            ),
        ),
        cc.Command(
            "submit",
            "submit a draft proposal",
            proposals.submit_proposal,
            args=(cc.arg("code"),),
            permission="scheduling",
        ),
        cc.Command(
            "withdraw",
            "withdraw a proposal",
            proposals.withdraw_proposal,
            args=(cc.arg("code"),),
            permission="scheduling",
        ),
        cc.Command(
            "decide",
            "accept or reject a reviewed proposal",
            proposals.decide_proposal,
            args=(cc.arg("code"), cc.arg("decision", choices=DECISIONS)),
            permission="scheduling",
        ),
        cc.Command(
            "add-co-investigator",
            "add a co-investigator to a draft",
            proposals.add_co_investigator,
            args=(
                cc.arg("code"),
                cc.arg("--investigator", required=True, dest="investigator_code"),
            ),
            fields={"proposal_code": "code", "investigator_code": "investigator_code"},
            permission="scheduling",
        ),
        cc.Command(
            "list-co-investigators",
            "list a proposal's co-investigators",
            proposals.list_co_investigators,
            args=(cc.arg("code"),),
            fields={"proposal_code": "code"},
            mutating=False,
            kind="rows",
            permission="read",
        ),
    )
