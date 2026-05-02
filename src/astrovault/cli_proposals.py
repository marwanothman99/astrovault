"""CLI surface for observing cycles and proposals (declarations only)."""

from __future__ import annotations

from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import constraints, cycles, proposals, research_programs
from astrovault.proposals import DECISIONS
from astrovault.vocab_operations import TWILIGHT_LEVELS
from astrovault.vocab_registry import CYCLE_STATUSES, SCIENCE_CATEGORIES

_CONSTRAINT_ARGS = (
    ca.opt("--min-altitude-deg", "min_altitude_deg"),
    ca.opt("--max-airmass", "max_airmass"),
    ca.arg(
        "--max-moon-illumination-percent",
        type=int,
        default=None,
        dest="max_moon_illumination_percent",
    ),
    ca.opt("--min-moon-separation-deg", "min_moon_separation_deg"),
    ca.choice("--twilight-level", TWILIGHT_LEVELS, dest="twilight_level"),
)


def register_proposals(subparsers: Any) -> None:
    cg.scheduling_group(
        subparsers,
        "cycle",
        "observing cycles",
        cmd.mutate(
            "create",
            "register an observing cycle",
            cycles.create_cycle,
            (
                ca.CODE,
                ca.NAME,
                ca.req("--starts-on", "starts_on"),
                ca.req("--ends-on", "ends_on"),
                ca.int_arg("--min-reviews", dest="min_reviews", default=2),
                ca.req("--max-requested-hours", "max_requested_hours"),
                ca.int_arg("--proprietary-months", dest="proprietary_months", default=12),
            ),
        ),
        cmd.show_command("cycle", cycles.get_cycle),
        cmd.list_command("cycles", cycles.list_cycles),
        cmd.status_command("cycle", CYCLE_STATUSES, cycles.set_cycle_status),
    )
    cg.scheduling_group(
        subparsers,
        "proposal",
        "observing proposals",
        cmd.mutate(
            "create",
            "draft a proposal",
            proposals.create_proposal,
            (
                ca.CODE,
                ca.req("--cycle", "cycle_code"),
                ca.req("--pi", "pi_code"),
                ca.req("--title"),
                ca.text_arg("--abstract"),
                ca.arg(
                    "--science-category",
                    required=True,
                    choices=SCIENCE_CATEGORIES,
                    dest="science_category",
                ),
                ca.req("--requested-hours", "requested_hours"),
                ca.opt("--program", "program_code"),
                *_CONSTRAINT_ARGS,
            ),
        ),
        cmd.show_command("proposal", proposals.get_proposal),
        cmd.list_command(
            "proposals",
            proposals.list_proposals,
            extra_args=(ca.opt("--cycle", "cycle_code"), ca.opt("--pi", "pi_code")),
        ),
        cmd.mutate("submit", "submit a draft proposal", proposals.submit_proposal, (ca.CODE,)),
        cmd.mutate("withdraw", "withdraw a proposal", proposals.withdraw_proposal, (ca.CODE,)),
        cmd.mutate(
            "decide",
            "accept or reject a reviewed proposal",
            proposals.decide_proposal,
            (ca.CODE, ca.arg("decision", choices=DECISIONS), ca.opt("--panel", "panel_code")),
        ),
        cmd.mutate(
            "link-program",
            "link a live proposal to a long-term program (or --clear)",
            research_programs.link_proposal,
            (ca.CODE, ca.opt("--program", "program_code")),
            fields={"proposal_code": "code"},
        ),
        cmd.mutate(
            "add-co-investigator",
            "add a co-investigator to a draft",
            proposals.add_co_investigator,
            (ca.CODE, ca.req("--investigator", "investigator_code")),
            fields={"proposal_code": "code"},
        ),
        cmd.read_command(
            "constraints",
            "show a proposal's observing constraint profile",
            constraints.get_proposal_constraints,
            (ca.CODE,),
            fields={"proposal_code": "code"},
        ),
        cmd.mutate_report(
            "set-constraints",
            "revise part of a live proposal's constraint profile",
            constraints.set_proposal_constraints,
            (ca.CODE, *_CONSTRAINT_ARGS),
            fields={"proposal_code": "code"},
        ),
        cmd.rows_command(
            "list-co-investigators",
            "list a proposal's co-investigators",
            proposals.list_co_investigators,
            (ca.CODE,),
            fields={"proposal_code": "code"},
        ),
    )
