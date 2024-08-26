"""CLI surface for staff operations (declarations only).

Groups: ``staff`` (members and certifications), ``shift`` (roster,
staffing requirements, coverage), ``swap`` (segregated shift swaps), and
``oncall`` (rota queries); handovers and the night log live in
``cli_handover``. Coverage, on-call, and gap reports are partial
answers: the payload prints in full and the exit code is 1 while anyone
is short.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_common as cc
from astrovault import oncall, operations_brief, roster_reports, shift_swaps, shifts, staff, staffing
from astrovault.declarations import (
    CERTIFICATIONS,
    SHIFT_KINDS,
    SHIFT_STATUSES,
    STAFF_ROLES,
    STAFF_STATUSES,
)


def register_staff(subparsers: Any) -> None:
    _staff(subparsers)
    _shifts(subparsers)
    _swaps(subparsers)
    _oncall(subparsers)


def _staff(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "staff",
        "staff members and certifications",
        cc.mutate(
            "create",
            "register a staff member",
            staff.create_staff_member,
            (
                cc.CODE,
                cc.req("--name", "full_name"),
                cc.req("--email"),
                cc.choice("--role", STAFF_ROLES, required=True, dest="staff_role"),
                cc.opt("--home-site", "home_site_code"),
                cc.int_arg("--max-shift-minutes", dest="max_shift_minutes", default=720),
                cc.int_arg("--min-rest-minutes", dest="min_rest_minutes", default=480),
            ),
        ),
        cc.show_command("staff member", staff.get_staff_member),
        cc.list_command(
            "staff members",
            staff.list_staff_members,
            extra_args=(
                cc.choice("--role", STAFF_ROLES, dest="staff_role"),
                cc.opt("--home-site", "home_site_code"),
            ),
        ),
        cc.status_command("staff member", STAFF_STATUSES, staff.set_staff_status),
        cc.mutate(
            "certify",
            "record a dated certification for a staff member",
            staff.add_certification,
            (
                cc.staff_arg(),
                cc.choice("--certification", CERTIFICATIONS, required=True),
                cc.req("--issued-on", "issued_on"),
                cc.req("--expires-on", "expires_on"),
            ),
        ),
        cc.report_command(
            "expiring",
            "certifications expired or expiring soon (exit 1 if any expired)",
            roster_reports.certification_expiry_report,
            (
                cc.opt("--as-of", "as_of"),
                cc.int_arg("--within-days", dest="within_days", default=30),
            ),
            exit_code=cc.exit_if("expired_count"),
        ),
        cc.report_command(
            "matrix",
            "latest certification status per member, pivoted by kind",
            operations_brief.certification_matrix,
            (
                cc.opt("--as-of", "as_of"),
                cc.choice("--role", STAFF_ROLES, dest="staff_role"),
            ),
        ),
        cc.paged_command(
            "certifications",
            "list a staff member's certifications with derived status",
            staff.list_certifications,
            (cc.staff_arg(), cc.opt("--as-of", "as_of")),
        ),
        permission="registry-write",
    )


# The rostered-shift argument shape, shared by create and its dry-run.
_SHIFT_ARGS = (
    cc.site_arg(),
    cc.staff_arg(),
    cc.choice("--kind", SHIFT_KINDS, required=True, dest="shift_kind"),
    cc.STARTS_AT,
    cc.ENDS_AT,
    cc.choice("--required-certification", CERTIFICATIONS),
)


def _shifts(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "shift",
        "rostered shifts and site coverage",
        cc.mutate(
            "create",
            "roster a shift (overlap, rest, length, certification checked)",
            shifts.create_shift,
            (cc.CODE, *_SHIFT_ARGS, cc.NOTES),
        ),
        cc.show_command("shift", shifts.get_shift),
        cc.list_command(
            "shifts",
            shifts.list_shifts,
            extra_args=(
                cc.site_arg(required=False),
                cc.staff_arg(required=False),
                cc.choice("--kind", SHIFT_KINDS, dest="shift_kind"),
            ),
        ),
        cc.status_command("shift", SHIFT_STATUSES, shifts.set_shift_status),
        cc.mutate(
            "set-requirement",
            "set a site's minimum roster for a shift kind",
            staffing.set_staffing_requirement,
            (
                cc.site_arg(),
                cc.choice("--kind", SHIFT_KINDS, required=True, dest="shift_kind"),
                cc.int_arg("--min-staff", required=True, dest="min_staff"),
            ),
        ),
        cc.paged_command(
            "requirements",
            "list site staffing requirements",
            staffing.list_staffing_requirements,
            (cc.site_arg(required=False),),
        ),
        cc.read_command(
            "check",
            "dry-run a proposed shift (exit 1 if it would be refused)",
            roster_reports.check_shift_candidate,
            _SHIFT_ARGS,
            exit_code=cc.exit_unless("ok"),
        ),
        cc.read_command(
            "available",
            "who could take a proposed shift (exit 1 if nobody can)",
            roster_reports.available_staff,
            (
                cc.site_arg(),
                cc.choice("--kind", SHIFT_KINDS, required=True, dest="shift_kind"),
                cc.STARTS_AT,
                cc.ENDS_AT,
                cc.choice("--required-certification", CERTIFICATIONS),
                cc.choice("--role", STAFF_ROLES, dest="staff_role"),
            ),
            exit_code=cc.exit_unless("available_count"),
        ),
        cc.report_command(
            "workload",
            "rostered minutes and outcomes per staff member over a range",
            roster_reports.workload_report,
            (
                cc.req("--from", "from_date"),
                cc.req("--to", "to_date"),
                cc.site_arg(required=False),
            ),
        ),
        cc.read_command(
            "coverage",
            "rostered vs minimum staff per kind (exit 1 if understaffed)",
            staffing.coverage_report,
            (
                cc.site_arg(),
                cc.date_arg(),
                cc.choice("--kind", SHIFT_KINDS, dest="shift_kind"),
            ),
            exit_code=cc.exit_if("understaffed"),
        ),
        cc.read_command(
            "coverage-range",
            "coverage per date over a range (exit 1 if any day understaffed)",
            staffing.coverage_range_report,
            (
                cc.site_arg(),
                cc.req("--from", "from_date"),
                cc.req("--to", "to_date"),
                cc.choice("--kind", SHIFT_KINDS, dest="shift_kind"),
            ),
            exit_code=cc.exit_if("understaffed"),
        ),
        cc.read_command(
            "calendar",
            "the roster as an iCalendar document for a range",
            operations_brief.roster_calendar,
            (
                cc.req("--from", "from_date"),
                cc.req("--to", "to_date"),
                cc.site_arg(required=False),
                cc.staff_arg(required=False),
                cc.choice("--kind", SHIFT_KINDS, dest="shift_kind"),
            ),
        ),
        permission="scheduling",
    )


def _swaps(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "swap",
        "shift swap requests",
        cc.mutate(
            "request",
            "request handing a scheduled shift to another staff member",
            shift_swaps.request_swap,
            (
                cc.CODE,
                cc.req("--shift", "shift_code"),
                cc.req("--requested-by", "requested_by"),
                cc.req("--replacement", "replacement_staff_code"),
                cc.REASON,
            ),
        ),
        cc.mutate(
            "approve",
            "approve a swap (actor must differ from requester; rechecked)",
            shift_swaps.approve_swap,
            (cc.CODE,),
        ),
        cc.mutate(
            "reject",
            "reject a swap with a reason (actor must differ from requester)",
            shift_swaps.reject_swap,
            (cc.CODE, cc.req("--reason")),
        ),
        cc.mutate(
            "cancel",
            "cancel your own pending swap request",
            shift_swaps.cancel_swap,
            (cc.CODE,),
        ),
        cc.show_command("swap request", shift_swaps.get_swap),
        cc.list_command(
            "swap requests",
            shift_swaps.list_swaps,
            extra_args=(
                cc.opt("--shift", "shift_code"),
                cc.opt("--requested-by", "requested_by"),
                cc.opt("--replacement", "replacement_staff_code"),
            ),
        ),
        permission="scheduling",
    )


def _oncall(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "oncall",
        "on-call rota queries",
        cc.read_command(
            "at",
            "who is on call at a site (exit 1 if nobody)",
            oncall.on_call_at,
            (cc.site_arg(), cc.opt("--at")),
            exit_code=cc.exit_unless("covered"),
        ),
        cc.read_command(
            "next",
            "next on-call shift at a site (exit 1 if none rostered)",
            oncall.next_on_call,
            (cc.site_arg(), cc.opt("--at")),
            exit_code=cc.exit_unless("found"),
        ),
        cc.read_command(
            "gaps",
            "on-call coverage gaps over a range (exit 1 on any gap)",
            oncall.coverage_gaps,
            (cc.site_arg(), cc.req("--from", "starts_at"), cc.req("--to", "ends_at")),
            exit_code=cc.exit_unless("fully_covered"),
        ),
    )
