"""CLI surface for TAC panels, assignments, long-term programs, rights.

Partial-answer command: ``assignment auto-assign`` exits 1 while any
proposal cannot reach its target reviewer count (the assignments that
could be made still stand and are reported in full).
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import (
    data_rights,
    panel_recommendations,
    research_programs,
    review_assignments,
    tac_panels,
)
from astrovault import vocab_coordination as vc
from astrovault.vocab_registry import SCIENCE_CATEGORIES

_PANEL = ca.req("--panel", "panel_code")
_PROPOSAL = ca.req("--proposal", "proposal_code")


def _panel(subparsers: Any) -> None:
    cg.scheduling_group(
        subparsers,
        "panel",
        "Time Allocation Committee panels",
        cmd.mutate(
            "create",
            "form a TAC panel for a cycle (chair becomes chair member)",
            tac_panels.create_panel,
            (
                ca.CODE,
                ca.req("--cycle", "cycle_code"),
                ca.NAME,
                ca.req("--chair", "chair_code"),
                ca.choice("--science-category", SCIENCE_CATEGORIES, dest="science_category"),
                ca.NOTES,
            ),
            derived={"notes": lambda a: a.notes or ""},
        ),
        cmd.show_command("panel", tac_panels.get_panel),
        cmd.list_command(
            "panels",
            tac_panels.list_panels,
            extra_args=(
                ca.opt("--cycle", "cycle_code"),
                ca.choice("--science-category", SCIENCE_CATEGORIES, dest="science_category"),
                ca.opt("--chair", "chair_code"),
            ),
        ),
        cmd.status_command("panel", vc.PANEL_STATUSES, tac_panels.set_panel_status),
        cmd.mutate(
            "add-member",
            "add an investigator to a panel",
            tac_panels.add_panel_member,
            (ca.CODE, ca.req("--investigator", "investigator_code")),
        ),
        cmd.mutate(
            "remove-member",
            "remove a member (not the chair, not with live assignments)",
            tac_panels.remove_panel_member,
            (ca.CODE, ca.req("--investigator", "investigator_code")),
        ),
        cmd.rows_command(
            "members",
            "list panel members",
            tac_panels.list_panel_members,
            (ca.CODE,),
        ),
        cmd.mutate(
            "declare-conflict",
            "declare a member conflict with an institution or proposal",
            tac_panels.declare_conflict,
            (
                ca.CODE,
                ca.req("--investigator", "investigator_code"),
                ca.opt("--institution", "institution_code"),
                ca.opt("--proposal", "proposal_code"),
                ca.req("--reason"),
            ),
        ),
        cmd.paged_command(
            "conflicts",
            "list declared panel conflicts",
            tac_panels.list_conflicts,
            (ca.CODE,),
            fields={"panel_code": "code"},
        ),
        cmd.mutate(
            "remove-conflict",
            "remove a declared conflict by id",
            tac_panels.remove_conflict,
            (ca.arg("conflict_id", type=int),),
        ),
        cmd.mutate(
            "recommend",
            "record a draft ranked recommendation for a proposal",
            panel_recommendations.create_recommendation,
            (
                ca.CODE,
                _PROPOSAL,
                ca.int_arg("--recommended-minutes", required=True, dest="recommended_minutes"),
                ca.int_arg("--rank", required=True),
                ca.req("--rationale"),
            ),
        ),
        cmd.mutate(
            "update-recommendation",
            "revise a draft recommendation",
            panel_recommendations.update_recommendation,
            (
                ca.arg("recommendation_id", type=int),
                ca.int_arg("--recommended-minutes", dest="recommended_minutes"),
                ca.int_arg("--rank"),
                ca.opt("--rationale"),
            ),
        ),
        cmd.mutate(
            "finalise-recommendation",
            "finalise a recommendation (needs a reviewing quorum)",
            panel_recommendations.finalise_recommendation,
            (ca.arg("recommendation_id", type=int),),
        ),
        cmd.row_command(
            "recommendation",
            "show one recommendation",
            panel_recommendations.get_recommendation,
            (ca.arg("recommendation_id", type=int),),
        ),
        cmd.paged_command(
            "recommendations",
            "list recommendations by panel, proposal, or status",
            panel_recommendations.list_recommendations,
            (
                ca.opt("--panel", "panel_code"),
                ca.opt("--proposal", "proposal_code"),
                ca.choice("--status", vc.RECOMMENDATION_STATUSES),
            ),
        ),
    )


def _assignment(subparsers: Any) -> None:
    cg.scheduling_group(
        subparsers,
        "assignment",
        "panel review assignments",
        cmd.mutate(
            "assign",
            "assign a panel member to review a proposal",
            review_assignments.assign_review,
            (
                _PANEL,
                _PROPOSAL,
                ca.req("--reviewer", "reviewer_code"),
                ca.req("--due-on", "due_on"),
            ),
        ),
        cmd.mutate_report(
            "auto-assign",
            "balance assignments across a panel (exit 1 if any proposal is short)",
            review_assignments.auto_assign_reviews,
            (_PANEL, ca.req("--due-on", "due_on"), ca.int_arg("--buffer", default=0)),
            exit_code=cmd.exit_if("unassignable_count"),
        ),
        cmd.row_command(
            "show",
            "show one assignment (overdue is derived)",
            review_assignments.get_assignment,
            (ca.arg("assignment_id", type=int), ca.opt("--as-of", "as_of")),
        ),
        cmd.paged_command(
            "list",
            "list assignments by panel, proposal, reviewer, or status",
            review_assignments.list_assignments,
            (
                ca.opt("--panel", "panel_code"),
                ca.opt("--proposal", "proposal_code"),
                ca.opt("--reviewer", "reviewer_code"),
                ca.choice("--status", vc.ASSIGNMENT_STATUSES),
                ca.opt("--as-of", "as_of"),
            ),
        ),
        cmd.mutate(
            "complete",
            "complete an assignment (requires the review on record)",
            review_assignments.complete_assignment,
            (ca.arg("assignment_id", type=int),),
        ),
        cmd.mutate(
            "decline",
            "decline an assignment with a reason, freeing reassignment",
            review_assignments.decline_assignment,
            (ca.arg("assignment_id", type=int), ca.req("--reason")),
        ),
    )


def _ltp(subparsers: Any) -> None:
    cg.scheduling_group(
        subparsers,
        "ltp",
        "long-term research programs",
        cmd.mutate(
            "create",
            "create a long-term research program",
            research_programs.create_research_program,
            (
                ca.CODE,
                ca.req("--pi", "pi_code"),
                ca.req("--title"),
                ca.int_arg("--cycles-span", required=True, dest="cycles_span"),
                ca.req("--total-requested-hours", "total_requested_hours"),
                ca.NOTES,
            ),
            derived={"notes": lambda a: a.notes or ""},
        ),
        cmd.show_command("long-term program", research_programs.get_research_program),
        cmd.list_command(
            "long-term programs",
            research_programs.list_research_programs,
            extra_args=(ca.opt("--pi", "pi_code"),),
        ),
        cmd.status_command(
            "long-term program",
            vc.RESEARCH_PROGRAM_STATUSES,
            research_programs.set_research_program_status,
        ),
        cmd.read_command(
            "progress",
            "allocated/used minutes and completion across cycles",
            research_programs.program_progress,
            (ca.CODE,),
        ),
    )


def _rights(subparsers: Any) -> None:
    cg.scheduling_group(
        subparsers,
        "rights",
        "data rights and proprietary periods",
        cmd.mutate(
            "set-policy",
            "set a cycle's default proprietary period in months",
            data_rights.set_cycle_proprietary_months,
            (
                ca.req("--cycle", "cycle_code"),
                ca.int_arg("--proprietary-months", required=True, dest="proprietary_months"),
            ),
            kind="row",
        ),
        cmd.mutate(
            "request-extension",
            "request a proprietary-period extension for a product",
            data_rights.request_extension,
            (
                ca.req("--product", "product_code"),
                ca.int_arg("--months", required=True, dest="extension_months"),
                ca.req("--reason"),
            ),
        ),
        cmd.mutate(
            "approve-extension",
            "approve an extension (segregated from the requester)",
            data_rights.approve_extension,
            (ca.arg("extension_id", type=int), ca.text_arg("--reason")),
        ),
        cmd.mutate(
            "reject-extension",
            "reject an extension with a reason (segregated)",
            data_rights.reject_extension,
            (ca.arg("extension_id", type=int), ca.req("--reason")),
        ),
        cmd.row_command(
            "extension",
            "show one extension request",
            data_rights.get_extension,
            (ca.arg("extension_id", type=int),),
        ),
        cmd.paged_command(
            "extensions",
            "list extension requests by product or status",
            data_rights.list_extensions,
            (ca.opt("--product", "product_code"), ca.choice("--status", vc.EXTENSION_STATUSES)),
        ),
        cmd.report_command(
            "releases",
            "upcoming embargo expiries and public-release dates",
            data_rights.public_release_report,
            (
                ca.req("--as-of", "as_of"),
                ca.int_arg("--within-days", default=90, dest="within_days"),
            ),
        ),
    )


def register_tac(subparsers: Any) -> None:
    _panel(subparsers)
    _assignment(subparsers)
    _ltp(subparsers)
    _rights(subparsers)
