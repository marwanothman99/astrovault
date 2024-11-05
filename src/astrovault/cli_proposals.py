"""CLI surface for observing cycles and proposals (declarations only)."""

from __future__ import annotations

from typing import Any

from astrovault import cli_common as cc
from astrovault import constraints, cycles, proposals, research_programs
from astrovault.declarations import CYCLE_STATUSES, SCIENCE_CATEGORIES, TWILIGHT_LEVELS
from astrovault.proposals import DECISIONS

_CONSTRAINT_ARGS = (
    cc.opt("--min-altitude-deg", "min_altitude_deg"),
    cc.opt("--max-airmass", "max_airmass"),
    cc.arg(
        "--max-moon-illumination-percent",
        type=int,
        default=None,
        dest="max_moon_illumination_percent",
    ),
    cc.opt("--min-moon-separation-deg", "min_moon_separation_deg"),
    cc.choice("--twilight-level", TWILIGHT_LEVELS, dest="twilight_level"),
)


def register_proposals(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "cycle",
        "observing cycles",
        cc.mutate(
            "create",
            "register an observing cycle",
            cycles.create_cycle,
            (
                cc.CODE,
                cc.NAME,
                cc.req("--starts-on", "starts_on"),
                cc.req("--ends-on", "ends_on"),
                cc.int_arg("--min-reviews", dest="min_reviews", default=2),
                cc.req("--max-requested-hours", "max_requested_hours"),
                cc.int_arg("--proprietary-months", dest="proprietary_months", default=12),
            ),
        ),
        cc.show_command("cycle", cycles.get_cycle),
        cc.list_command("cycles", cycles.list_cycles),
        cc.status_command("cycle", CYCLE_STATUSES, cycles.set_cycle_status),
        permission="scheduling",
    )
    cc.add_group(
        subparsers,
        "proposal",
        "observing proposals",
        cc.mutate(
            "create",
            "draft a proposal",
            proposals.create_proposal,
            (
                cc.CODE,
                cc.req("--cycle", "cycle_code"),
                cc.req("--pi", "pi_code"),
                cc.req("--title"),
                cc.text_arg("--abstract"),
                cc.arg(
                    "--science-category",
                    required=True,
                    choices=SCIENCE_CATEGORIES,
                    dest="science_category",
                ),
                cc.req("--requested-hours", "requested_hours"),
                cc.opt("--program", "program_code"),
                *_CONSTRAINT_ARGS,
            ),
        ),
        cc.show_command("proposal", proposals.get_proposal),
        cc.list_command(
            "proposals",
            proposals.list_proposals,
            extra_args=(cc.opt("--cycle", "cycle_code"), cc.opt("--pi", "pi_code")),
        ),
        cc.mutate("submit", "submit a draft proposal", proposals.submit_proposal, (cc.CODE,)),
        cc.mutate("withdraw", "withdraw a proposal", proposals.withdraw_proposal, (cc.CODE,)),
        cc.mutate(
            "decide",
            "accept or reject a reviewed proposal",
            proposals.decide_proposal,
            (cc.CODE, cc.arg("decision", choices=DECISIONS), cc.opt("--panel", "panel_code")),
        ),
        cc.mutate(
            "link-program",
            "link a live proposal to a long-term program (or --clear)",
            research_programs.link_proposal,
            (cc.CODE, cc.opt("--program", "program_code")),
            fields={"proposal_code": "code", "program_code": "program_code"},
        ),
        cc.mutate(
            "add-co-investigator",
            "add a co-investigator to a draft",
            proposals.add_co_investigator,
            (cc.CODE, cc.req("--investigator", "investigator_code")),
            fields={"proposal_code": "code", "investigator_code": "investigator_code"},
        ),
        cc.read_command(
            "constraints",
            "show a proposal's observing constraint profile",
            constraints.get_proposal_constraints,
            (cc.CODE,),
            fields={"proposal_code": "code"},
        ),
        cc.mutate(
            "set-constraints",
            "revise part of a live proposal's constraint profile",
            constraints.set_proposal_constraints,
            (cc.CODE, *_CONSTRAINT_ARGS),
            fields={
                "proposal_code": "code",
                "min_altitude_deg": "min_altitude_deg",
                "max_airmass": "max_airmass",
                "max_moon_illumination_percent": "max_moon_illumination_percent",
                "min_moon_separation_deg": "min_moon_separation_deg",
                "twilight_level": "twilight_level",
            },
            kind="report",
        ),
        cc.read_command(
            "list-co-investigators",
            "list a proposal's co-investigators",
            proposals.list_co_investigators,
            (cc.CODE,),
            fields={"proposal_code": "code"},
            kind="rows",
        ),
        permission="scheduling",
    )
