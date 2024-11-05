"""CLI surface for TAC panels, assignments, long-term programs, rights.

Partial-answer command: ``assignment auto-assign`` exits 1 while any
proposal cannot reach its target reviewer count (the assignments that
could be made still stand and are reported in full).
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_common as cc
from astrovault import (
    data_rights,
    panel_recommendations,
    research_programs,
    review_assignments,
    tac_panels,
)
from astrovault.declarations import (
    ASSIGNMENT_STATUSES,
    EXTENSION_STATUSES,
    PANEL_STATUSES,
    RECOMMENDATION_STATUSES,
    RESEARCH_PROGRAM_STATUSES,
    SCIENCE_CATEGORIES,
)

_PANEL = cc.req("--panel", "panel_code")
_PROPOSAL = cc.req("--proposal", "proposal_code")


def _panel(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "panel",
        "Time Allocation Committee panels",
        cc.mutate(
            "create",
            "form a TAC panel for a cycle (chair becomes chair member)",
            tac_panels.create_panel,
            (
                cc.CODE,
                cc.req("--cycle", "cycle_code"),
                cc.NAME,
                cc.req("--chair", "chair_code"),
                cc.choice("--science-category", SCIENCE_CATEGORIES, dest="science_category"),
                cc.NOTES,
            ),
            derived={"notes": lambda a: a.notes or ""},
        ),
        cc.show_command("panel", tac_panels.get_panel),
        cc.list_command(
            "panels",
            tac_panels.list_panels,
            extra_args=(
                cc.opt("--cycle", "cycle_code"),
                cc.choice("--science-category", SCIENCE_CATEGORIES, dest="science_category"),
                cc.opt("--chair", "chair_code"),
            ),
        ),
        cc.status_command("panel", PANEL_STATUSES, tac_panels.set_panel_status),
        cc.mutate(
            "add-member",
            "add an investigator to a panel",
            tac_panels.add_panel_member,
            (cc.CODE, cc.req("--investigator", "investigator_code")),
            fields={"panel_code": "code", "investigator_code": "investigator_code"},
        ),
        cc.mutate(
            "remove-member",
            "remove a member (not the chair, not with live assignments)",
            tac_panels.remove_panel_member,
            (cc.CODE, cc.req("--investigator", "investigator_code")),
            fields={"panel_code": "code", "investigator_code": "investigator_code"},
        ),
        cc.read_command(
            "members",
            "list panel members",
            tac_panels.list_panel_members,
            (cc.CODE,),
            fields={"panel_code": "code"},
            kind="rows",
        ),
        cc.mutate(
            "declare-conflict",
            "declare a member conflict with an institution or proposal",
            tac_panels.declare_conflict,
            (
                cc.CODE,
                cc.req("--investigator", "investigator_code"),
                cc.opt("--institution", "institution_code"),
                cc.opt("--proposal", "proposal_code"),
                cc.req("--reason"),
            ),
            fields={
                "panel_code": "code",
                "investigator_code": "investigator_code",
                "institution_code": "institution_code",
                "proposal_code": "proposal_code",
                "reason": "reason",
            },
        ),
        cc.paged_command(
            "conflicts",
            "list declared panel conflicts",
            tac_panels.list_conflicts,
            (cc.CODE,),
            fields={"panel_code": "code"},
        ),
        cc.mutate(
            "remove-conflict",
            "remove a declared conflict by id",
            tac_panels.remove_conflict,
            (cc.arg("conflict_id", type=int),),
        ),
        cc.mutate(
            "recommend",
            "record a draft ranked recommendation for a proposal",
            panel_recommendations.create_recommendation,
            (
                cc.CODE,
                _PROPOSAL,
                cc.int_arg("--recommended-minutes", required=True, dest="recommended_minutes"),
                cc.int_arg("--rank", required=True),
                cc.req("--rationale"),
            ),
            fields={
                "panel_code": "code",
                "proposal_code": "proposal_code",
                "recommended_minutes": "recommended_minutes",
                "rank": "rank",
                "rationale": "rationale",
            },
        ),
        cc.mutate(
            "update-recommendation",
            "revise a draft recommendation",
            panel_recommendations.update_recommendation,
            (
                cc.arg("recommendation_id", type=int),
                cc.int_arg("--recommended-minutes", dest="recommended_minutes"),
                cc.int_arg("--rank"),
                cc.opt("--rationale"),
            ),
        ),
        cc.mutate(
            "finalise-recommendation",
            "finalise a recommendation (needs a reviewing quorum)",
            panel_recommendations.finalise_recommendation,
            (cc.arg("recommendation_id", type=int),),
        ),
        cc.read_command(
            "recommendation",
            "show one recommendation",
            panel_recommendations.get_recommendation,
            (cc.arg("recommendation_id", type=int),),
            kind="row",
        ),
        cc.paged_command(
            "recommendations",
            "list recommendations by panel, proposal, or status",
            panel_recommendations.list_recommendations,
            (
                cc.opt("--panel", "panel_code"),
                cc.opt("--proposal", "proposal_code"),
                cc.choice("--status", RECOMMENDATION_STATUSES),
            ),
        ),
        permission="scheduling",
    )


def _assignment(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "assignment",
        "panel review assignments",
        cc.mutate(
            "assign",
            "assign a panel member to review a proposal",
            review_assignments.assign_review,
            (
                _PANEL,
                _PROPOSAL,
                cc.req("--reviewer", "reviewer_code"),
                cc.req("--due-on", "due_on"),
            ),
        ),
        cc.mutate(
            "auto-assign",
            "balance assignments across a panel (exit 1 if any proposal is short)",
            review_assignments.auto_assign_reviews,
            (_PANEL, cc.req("--due-on", "due_on"), cc.int_arg("--buffer", default=0)),
            kind="report",
            exit_code=cc.exit_if("unassignable_count"),
        ),
        cc.read_command(
            "show",
            "show one assignment (overdue is derived)",
            review_assignments.get_assignment,
            (cc.arg("assignment_id", type=int), cc.opt("--as-of", "as_of")),
            kind="row",
        ),
        cc.paged_command(
            "list",
            "list assignments by panel, proposal, reviewer, or status",
            review_assignments.list_assignments,
            (
                cc.opt("--panel", "panel_code"),
                cc.opt("--proposal", "proposal_code"),
                cc.opt("--reviewer", "reviewer_code"),
                cc.choice("--status", ASSIGNMENT_STATUSES),
                cc.opt("--as-of", "as_of"),
            ),
        ),
        cc.mutate(
            "complete",
            "complete an assignment (requires the review on record)",
            review_assignments.complete_assignment,
            (cc.arg("assignment_id", type=int),),
        ),
        cc.mutate(
            "decline",
            "decline an assignment with a reason, freeing reassignment",
            review_assignments.decline_assignment,
            (cc.arg("assignment_id", type=int), cc.req("--reason")),
        ),
        permission="scheduling",
    )


def _ltp(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "ltp",
        "long-term research programs",
        cc.mutate(
            "create",
            "create a long-term research program",
            research_programs.create_research_program,
            (
                cc.CODE,
                cc.req("--pi", "pi_code"),
                cc.req("--title"),
                cc.int_arg("--cycles-span", required=True, dest="cycles_span"),
                cc.req("--total-requested-hours", "total_requested_hours"),
                cc.NOTES,
            ),
            derived={"notes": lambda a: a.notes or ""},
        ),
        cc.show_command("long-term program", research_programs.get_research_program),
        cc.list_command(
            "long-term programs",
            research_programs.list_research_programs,
            extra_args=(cc.opt("--pi", "pi_code"),),
        ),
        cc.status_command(
            "long-term program",
            RESEARCH_PROGRAM_STATUSES,
            research_programs.set_research_program_status,
        ),
        cc.read_command(
            "progress",
            "allocated/used minutes and completion across cycles",
            research_programs.program_progress,
            (cc.CODE,),
            kind="report",
        ),
        permission="scheduling",
    )


def _rights(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "rights",
        "data rights and proprietary periods",
        cc.mutate(
            "set-policy",
            "set a cycle's default proprietary period in months",
            data_rights.set_cycle_proprietary_months,
            (
                cc.req("--cycle", "cycle_code"),
                cc.int_arg("--proprietary-months", required=True, dest="proprietary_months"),
            ),
            kind="row",
        ),
        cc.mutate(
            "request-extension",
            "request a proprietary-period extension for a product",
            data_rights.request_extension,
            (
                cc.req("--product", "product_code"),
                cc.int_arg("--months", required=True, dest="extension_months"),
                cc.req("--reason"),
            ),
        ),
        cc.mutate(
            "approve-extension",
            "approve an extension (segregated from the requester)",
            data_rights.approve_extension,
            (cc.arg("extension_id", type=int), cc.text_arg("--reason")),
        ),
        cc.mutate(
            "reject-extension",
            "reject an extension with a reason (segregated)",
            data_rights.reject_extension,
            (cc.arg("extension_id", type=int), cc.req("--reason")),
        ),
        cc.read_command(
            "extension",
            "show one extension request",
            data_rights.get_extension,
            (cc.arg("extension_id", type=int),),
            kind="row",
        ),
        cc.paged_command(
            "extensions",
            "list extension requests by product or status",
            data_rights.list_extensions,
            (cc.opt("--product", "product_code"), cc.choice("--status", EXTENSION_STATUSES)),
        ),
        cc.report_command(
            "releases",
            "upcoming embargo expiries and public-release dates",
            data_rights.public_release_report,
            (
                cc.req("--as-of", "as_of"),
                cc.int_arg("--within-days", default=90, dest="within_days"),
            ),
        ),
        permission="scheduling",
    )


def register_tac(subparsers: Any) -> None:
    _panel(subparsers)
    _assignment(subparsers)
    _ltp(subparsers)
    _rights(subparsers)
