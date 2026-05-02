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

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import operations_brief, roster_planner, roster_reports, shifts, staff, staffing
from astrovault import vocab_coordination as vc
from astrovault.cli_roster import register_roster


def register_staff(subparsers: Any) -> None:
    _staff(subparsers)
    _shifts(subparsers)
    register_roster(subparsers)


def _staff(subparsers: Any) -> None:
    cg.registry_group(
        subparsers,
        "staff",
        "staff members and certifications",
        cmd.mutate(
            "create",
            "register a staff member",
            staff.create_staff_member,
            (
                ca.CODE,
                ca.req("--name", "full_name"),
                ca.req("--email"),
                ca.choice("--role", vc.STAFF_ROLES, required=True, dest="staff_role"),
                ca.opt("--home-site", "home_site_code"),
                ca.int_arg("--max-shift-minutes", dest="max_shift_minutes", default=720),
                ca.int_arg("--min-rest-minutes", dest="min_rest_minutes", default=480),
            ),
        ),
        cmd.show_command("staff member", staff.get_staff_member),
        cmd.list_command(
            "staff members",
            staff.list_staff_members,
            extra_args=(
                ca.choice("--role", vc.STAFF_ROLES, dest="staff_role"),
                ca.opt("--home-site", "home_site_code"),
            ),
        ),
        cmd.status_command("staff member", vc.STAFF_STATUSES, staff.set_staff_status),
        cmd.mutate(
            "certify",
            "record a dated certification for a staff member",
            staff.add_certification,
            (
                ca.staff_arg(),
                ca.choice("--certification", vc.CERTIFICATIONS, required=True),
                ca.req("--issued-on", "issued_on"),
                ca.req("--expires-on", "expires_on"),
            ),
        ),
        cmd.report_command(
            "expiring",
            "certifications expired or expiring soon (exit 1 if any expired)",
            roster_reports.certification_expiry_report,
            (
                ca.opt("--as-of", "as_of"),
                ca.int_arg("--within-days", dest="within_days", default=30),
            ),
            exit_code=cmd.exit_if("expired_count"),
        ),
        cmd.report_command(
            "matrix",
            "latest certification status per member, pivoted by kind",
            operations_brief.certification_matrix,
            (ca.opt("--as-of", "as_of"), ca.choice("--role", vc.STAFF_ROLES, dest="staff_role")),
        ),
        cmd.paged_command(
            "certifications",
            "list a staff member's certifications with derived status",
            staff.list_certifications,
            (ca.staff_arg(), ca.opt("--as-of", "as_of")),
        ),
    )


# Planner arguments, shared by the dry-run and its applying twin.
_PLAN_ARGS = (
    ca.site_arg(),
    ca.req("--from", "from_date"),
    ca.req("--to", "to_date"),
    ca.choice("--kind", vc.SHIFT_KINDS, required=True, dest="shift_kind"),
    ca.choice("--required-certification", vc.CERTIFICATIONS),
    ca.choice("--role", vc.STAFF_ROLES, dest="staff_role"),
    ca.int_arg("--start-hour", dest="start_hour"),
    ca.int_arg("--duration-minutes", dest="duration_minutes"),
)

# The rostered-shift argument shape, shared by create and its dry-run.
_SHIFT_ARGS = (
    ca.site_arg(),
    ca.staff_arg(),
    ca.choice("--kind", vc.SHIFT_KINDS, required=True, dest="shift_kind"),
    ca.STARTS_AT,
    ca.ENDS_AT,
    ca.choice("--required-certification", vc.CERTIFICATIONS),
)


def _shifts(subparsers: Any) -> None:
    cg.scheduling_group(
        subparsers,
        "shift",
        "rostered shifts and site coverage",
        cmd.mutate(
            "create",
            "roster a shift (overlap, rest, length, certification checked)",
            shifts.create_shift,
            (ca.CODE, *_SHIFT_ARGS, ca.NOTES),
        ),
        cmd.show_command("shift", shifts.get_shift),
        cmd.list_command(
            "shifts",
            shifts.list_shifts,
            extra_args=(
                ca.site_arg(required=False),
                ca.staff_arg(required=False),
                ca.choice("--kind", vc.SHIFT_KINDS, dest="shift_kind"),
            ),
        ),
        cmd.status_command("shift", vc.SHIFT_STATUSES, shifts.set_shift_status),
        cmd.mutate(
            "set-requirement",
            "set a site's minimum roster for a shift kind",
            staffing.set_staffing_requirement,
            (
                ca.site_arg(),
                ca.choice("--kind", vc.SHIFT_KINDS, required=True, dest="shift_kind"),
                ca.int_arg("--min-staff", required=True, dest="min_staff"),
            ),
        ),
        cmd.paged_command(
            "requirements",
            "list site staffing requirements",
            staffing.list_staffing_requirements,
            (ca.site_arg(required=False),),
        ),
        cmd.partial_report(
            "check",
            "dry-run a proposed shift (exit 1 if it would be refused)",
            roster_reports.check_shift_candidate,
            _SHIFT_ARGS,
            paged=False,
        ),
        cmd.read_command(
            "available",
            "who could take a proposed shift (exit 1 if nobody can)",
            roster_reports.available_staff,
            (
                ca.site_arg(),
                ca.choice("--kind", vc.SHIFT_KINDS, required=True, dest="shift_kind"),
                ca.STARTS_AT,
                ca.ENDS_AT,
                ca.choice("--required-certification", vc.CERTIFICATIONS),
                ca.choice("--role", vc.STAFF_ROLES, dest="staff_role"),
            ),
            exit_code=cmd.exit_unless("available_count"),
        ),
        cmd.report_command(
            "workload",
            "rostered minutes and outcomes per staff member over a range",
            roster_reports.workload_report,
            (ca.req("--from", "from_date"), ca.req("--to", "to_date"), ca.site_arg(required=False)),
        ),
        cmd.read_command(
            "coverage",
            "rostered vs minimum staff per kind (exit 1 if understaffed)",
            staffing.coverage_report,
            (ca.site_arg(), ca.date_arg(), ca.choice("--kind", vc.SHIFT_KINDS, dest="shift_kind")),
            exit_code=cmd.exit_if("understaffed"),
        ),
        cmd.read_command(
            "coverage-range",
            "coverage per date over a range (exit 1 if any day understaffed)",
            staffing.coverage_range_report,
            (
                ca.site_arg(),
                ca.req("--from", "from_date"),
                ca.req("--to", "to_date"),
                ca.choice("--kind", vc.SHIFT_KINDS, dest="shift_kind"),
            ),
            exit_code=cmd.exit_if("understaffed"),
        ),
        cmd.read_command(
            "plan",
            "propose assignments filling a staffing shortfall (exit 1 if unfilled)",
            roster_planner.plan_roster,
            _PLAN_ARGS,
            exit_code=cmd.exit_unless("fully_staffed"),
        ),
        cmd.mutate(
            "apply-plan",
            "roster the planner's proposals (exit 1 if any refused/unfilled)",
            roster_planner.apply_roster_plan,
            _PLAN_ARGS,
            exit_code=cmd.exit_unless("fully_staffed"),
        ),
        cmd.read_command(
            "calendar",
            "the roster as an iCalendar document for a range",
            operations_brief.roster_calendar,
            (
                ca.req("--from", "from_date"),
                ca.req("--to", "to_date"),
                ca.site_arg(required=False),
                ca.staff_arg(required=False),
                ca.choice("--kind", vc.SHIFT_KINDS, dest="shift_kind"),
            ),
        ),
    )
