"""CLI surface for targets and observing runs (declarations only)."""

from __future__ import annotations

from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import run_lifecycle, run_targets, run_visibility, runs, schedule, targets
from astrovault import vocab_registry as vr


def register_observing(subparsers: Any) -> None:
    cg.registry_group(
        subparsers,
        "target",
        "observing targets",
        cmd.mutate(
            "create",
            "register a target",
            targets.create_target,
            (
                ca.CODE,
                ca.NAME,
                ca.arg(
                    "--object-type",
                    required=True,
                    choices=vr.TARGET_OBJECT_TYPES,
                    dest="object_type",
                ),
                ca.arg("--ra-deg", type=float, default=None, dest="ra_deg"),
                ca.arg("--dec-deg", type=float, default=None, dest="dec_deg"),
                ca.arg(
                    "--ra", default=None, dest="ra_sexagesimal", help="right ascension HH:MM:SS.ss"
                ),
                ca.arg(
                    "--dec", default=None, dest="dec_sexagesimal", help="declination [+-]DD:MM:SS.s"
                ),
                ca.arg("--magnitude", type=float, default=None),
                ca.text_arg("--catalogue"),
                ca.NOTES,
            ),
        ),
        cmd.show_command("target", targets.get_target),
        cmd.list_command(
            "targets",
            targets.list_targets,
            extra_args=(
                ca.arg(
                    "--object-type",
                    default=None,
                    choices=vr.TARGET_OBJECT_TYPES,
                    dest="object_type",
                ),
            ),
        ),
        cmd.status_command("target", vr.TARGET_STATUSES, targets.set_target_status),
    )
    _runs(subparsers)


def _runs(subparsers: Any) -> None:
    cg.scheduling_group(
        subparsers,
        "run",
        "observing runs",
        cmd.mutate(
            "create",
            "schedule an observing run against an allocation",
            runs.create_run,
            (
                ca.CODE,
                ca.int_arg("--allocation", required=True, dest="allocation_id"),
                ca.telescope_arg(),
                ca.instrument_arg(required=False),
                ca.req("--observer", "observer_code"),
                ca.STARTS_AT,
                ca.ENDS_AT,
                ca.NOTES,
                ca.opt("--duty-operator", "duty_operator_code"),
                ca.arg(
                    "--enforce-visibility",
                    action="store_true",
                    dest="enforce_visibility",
                    help="refuse windows violating twilight/Moon constraints",
                ),
            ),
        ),
        cmd.show_command("run", runs.get_run),
        cmd.paged_command(
            "list",
            "list observing runs",
            runs.list_runs,
            (
                ca.choice("--status", vr.RUN_STATUSES),
                ca.telescope_arg(required=False),
                ca.opt("--observer", "observer_code"),
                ca.int_arg("--allocation", dest="allocation_id"),
                ca.opt("--duty-operator", "duty_operator_code"),
                ca.opt("--search"),
            ),
        ),
        cmd.mutate(
            "start",
            "start a scheduled run (safety-gated)",
            run_lifecycle.start_run,
            (
                ca.CODE,
                ca.arg(
                    "--override-conditions",
                    default=None,
                    dest="override_conditions",
                    help="reason to start despite unsafe conditions (audited)",
                ),
            ),
        ),
        cmd.code_mutate(
            "complete",
            "complete an in-progress run",
            run_lifecycle.complete_run,
            ca.int_arg("--actual-minutes", dest="actual_minutes"),
        ),
        cmd.code_mutate("cancel", "cancel a run", run_lifecycle.cancel_run),
        cmd.code_mutate(
            "weather-lost", "mark a run lost to weather", run_lifecycle.weather_lost_run
        ),
        cmd.mutate(
            "add-target",
            "plan a target on a scheduled run",
            run_targets.add_run_target,
            (
                ca.CODE,
                ca.target_arg(),
                ca.int_arg("--sequence", required=True),
                ca.int_arg("--planned-minutes", required=True, dest="planned_minutes"),
                ca.arg("--priority", default="normal", choices=vr.RUN_TARGET_PRIORITIES),
                ca.opt("--duty-operator", "duty_operator_code"),
                ca.arg(
                    "--enforce-visibility",
                    action="store_true",
                    dest="enforce_visibility",
                    help="refuse targets violating the constraint profile",
                ),
            ),
            fields={"run_code": "code"},
            omit=("duty_operator_code",),
        ),
        cmd.mutate(
            "remove-target",
            "remove a target from a scheduled run's plan",
            run_targets.remove_run_target,
            (ca.CODE, ca.target_arg()),
            fields={"run_code": "code"},
        ),
        cmd.rows_command(
            "list-targets",
            "list a run's target plan in sequence order",
            run_targets.list_run_targets,
            (ca.CODE,),
            fields={"run_code": "code"},
        ),
        cmd.mutate_rows(
            "reorder-targets",
            "reorder a scheduled run's target plan",
            run_targets.reorder_run_targets,
            (ca.CODE, ca.arg("--order", required=True, help="comma-separated target codes")),
            fields={"run_code": "code"},
        ),
        cmd.mutate(
            "mark-target",
            "mark a planned target observed or skipped",
            run_targets.mark_run_target,
            (ca.CODE, ca.target_arg(), ca.arg("status", choices=vr.RUN_TARGET_STATUSES)),
            fields={"run_code": "code"},
        ),
        cmd.partial_report(
            "check-visibility",
            "check planned targets against the proposal constraints",
            run_visibility.check_run_visibility,
            (ca.CODE,),
            paged=False,
            fields={"run_code": "code"},
        ),
        cmd.read_command(
            "schedule",
            "night schedule for a site on a UTC date",
            schedule.night_schedule,
            (ca.site_arg(), ca.date_arg()),
        ),
    )
