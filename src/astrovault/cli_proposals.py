"""CLI surface for observing cycles and proposals (declarations only)."""

from __future__ import annotations

from typing import Any

from astrovault import cli_common as cc
from astrovault import constraints, cycles, proposals
from astrovault.declarations import CYCLE_STATUSES, SCIENCE_CATEGORIES, TWILIGHT_LEVELS
from astrovault.proposals import DECISIONS

_CONSTRAINT_ARGS = (
    cc.arg("--min-altitude-deg", default=None, dest="min_altitude_deg"),
    cc.arg("--max-airmass", default=None, dest="max_airmass"),
    cc.arg(
        "--max-moon-illumination-percent",
        type=int,
        default=None,
        dest="max_moon_illumination_percent",
    ),
    cc.arg("--min-moon-separation-deg", default=None, dest="min_moon_separation_deg"),
    cc.arg("--twilight-level", default=None, choices=TWILIGHT_LEVELS, dest="twilight_level"),
)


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
                *_CONSTRAINT_ARGS,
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
            "constraints",
            "show a proposal's observing constraint profile",
            constraints.get_proposal_constraints,
            args=(cc.arg("code"),),
            fields={"proposal_code": "code"},
            mutating=False,
            kind="report",
            permission="read",
        ),
        cc.Command(
            "set-constraints",
            "revise part of a live proposal's constraint profile",
            constraints.set_proposal_constraints,
            args=(cc.arg("code"), *_CONSTRAINT_ARGS),
            fields={
                "proposal_code": "code",
                "min_altitude_deg": "min_altitude_deg",
                "max_airmass": "max_airmass",
                "max_moon_illumination_percent": "max_moon_illumination_percent",
                "min_moon_separation_deg": "min_moon_separation_deg",
                "twilight_level": "twilight_level",
            },
            kind="report",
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
