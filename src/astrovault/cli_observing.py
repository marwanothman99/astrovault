"""CLI surface for targets and observing runs (declarations only)."""

from __future__ import annotations

from typing import Any

from astrovault import cli_common as cc
from astrovault import run_lifecycle, run_targets, run_visibility, runs, schedule, targets
from astrovault.declarations import (
    RUN_STATUSES,
    RUN_TARGET_PRIORITIES,
    RUN_TARGET_STATUSES,
    TARGET_OBJECT_TYPES,
    TARGET_STATUSES,
)


def register_observing(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "target",
        "observing targets",
        cc.Command(
            "create",
            "register a target",
            targets.create_target,
            args=(
                cc.arg("code"),
                cc.arg("--name", required=True),
                cc.arg(
                    "--object-type", required=True, choices=TARGET_OBJECT_TYPES, dest="object_type"
                ),
                cc.arg("--ra-deg", type=float, default=None, dest="ra_deg"),
                cc.arg("--dec-deg", type=float, default=None, dest="dec_deg"),
                cc.arg(
                    "--ra", default=None, dest="ra_sexagesimal", help="right ascension HH:MM:SS.ss"
                ),
                cc.arg(
                    "--dec", default=None, dest="dec_sexagesimal", help="declination [+-]DD:MM:SS.s"
                ),
                cc.arg("--magnitude", type=float, default=None),
                cc.arg("--catalogue", default=""),
                cc.arg("--notes", default=""),
            ),
            permission="registry-write",
        ),
        cc.show_command("target", targets.get_target),
        cc.list_command(
            "targets",
            targets.list_targets,
            extra_args=(
                cc.arg(
                    "--object-type", default=None, choices=TARGET_OBJECT_TYPES, dest="object_type"
                ),
            ),
        ),
        cc.status_command("target", TARGET_STATUSES, targets.set_target_status, "registry-write"),
    )
    _runs(subparsers)


def _runs(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "run",
        "observing runs",
        cc.Command(
            "create",
            "schedule an observing run against an allocation",
            runs.create_run,
            args=(
                cc.arg("code"),
                cc.arg("--allocation", type=int, required=True, dest="allocation_id"),
                cc.arg("--telescope", required=True, dest="telescope_code"),
                cc.arg("--instrument", default=None, dest="instrument_code"),
                cc.arg("--observer", required=True, dest="observer_code"),
                cc.arg("--starts-at", required=True, dest="starts_at"),
                cc.arg("--ends-at", required=True, dest="ends_at"),
                cc.arg("--notes", default=""),
                cc.arg(
                    "--enforce-visibility",
                    action="store_true",
                    dest="enforce_visibility",
                    help="refuse windows violating twilight/Moon constraints",
                ),
            ),
            permission="scheduling",
        ),
        cc.show_command("run", runs.get_run),
        cc.paged_command(
            "list",
            "list observing runs",
            runs.list_runs,
            args=(
                cc.arg("--status", default=None, choices=RUN_STATUSES),
                cc.arg("--telescope", default=None, dest="telescope_code"),
                cc.arg("--observer", default=None, dest="observer_code"),
                cc.arg("--allocation", type=int, default=None, dest="allocation_id"),
                cc.arg("--search", default=None),
            ),
        ),
        cc.Command(
            "start",
            "start a scheduled run (safety-gated)",
            run_lifecycle.start_run,
            args=(
                cc.arg("code"),
                cc.arg(
                    "--override-conditions",
                    default=None,
                    dest="override_conditions",
                    help="reason to start despite unsafe conditions (audited)",
                ),
            ),
            permission="scheduling",
        ),
        cc.Command(
            "complete",
            "complete an in-progress run",
            run_lifecycle.complete_run,
            args=(
                cc.arg("code"),
                cc.arg("--actual-minutes", type=int, default=None, dest="actual_minutes"),
            ),
            permission="scheduling",
        ),
        cc.Command(
            "cancel",
            "cancel a run",
            run_lifecycle.cancel_run,
            args=(cc.arg("code"),),
            permission="scheduling",
        ),
        cc.Command(
            "weather-lost",
            "mark a run lost to weather",
            run_lifecycle.weather_lost_run,
            args=(cc.arg("code"),),
            permission="scheduling",
        ),
        cc.Command(
            "add-target",
            "plan a target on a scheduled run",
            run_targets.add_run_target,
            args=(
                cc.arg("code"),
                cc.arg("--target", required=True, dest="target_code"),
                cc.arg("--sequence", type=int, required=True),
                cc.arg("--planned-minutes", type=int, required=True, dest="planned_minutes"),
                cc.arg("--priority", default="normal", choices=RUN_TARGET_PRIORITIES),
                cc.arg(
                    "--enforce-visibility",
                    action="store_true",
                    dest="enforce_visibility",
                    help="refuse targets violating the constraint profile",
                ),
            ),
            fields={
                "run_code": "code",
                "target_code": "target_code",
                "sequence": "sequence",
                "planned_minutes": "planned_minutes",
                "priority": "priority",
                "enforce_visibility": "enforce_visibility",
            },
            permission="scheduling",
        ),
        cc.Command(
            "remove-target",
            "remove a target from a scheduled run's plan",
            run_targets.remove_run_target,
            args=(cc.arg("code"), cc.arg("--target", required=True, dest="target_code")),
            fields={"run_code": "code", "target_code": "target_code"},
            permission="scheduling",
        ),
        cc.Command(
            "list-targets",
            "list a run's target plan in sequence order",
            run_targets.list_run_targets,
            args=(cc.arg("code"),),
            fields={"run_code": "code"},
            mutating=False,
            kind="rows",
            permission="read",
        ),
        cc.Command(
            "reorder-targets",
            "reorder a scheduled run's target plan",
            run_targets.reorder_run_targets,
            args=(
                cc.arg("code"),
                cc.arg("--order", required=True, help="comma-separated target codes"),
            ),
            fields={"run_code": "code", "order": "order"},
            kind="rows",
            permission="scheduling",
        ),
        cc.Command(
            "mark-target",
            "mark a planned target observed or skipped",
            run_targets.mark_run_target,
            args=(
                cc.arg("code"),
                cc.arg("--target", required=True, dest="target_code"),
                cc.arg("status", choices=RUN_TARGET_STATUSES),
            ),
            fields={"run_code": "code", "target_code": "target_code", "status": "status"},
            permission="scheduling",
        ),
        cc.Command(
            "check-visibility",
            "check planned targets against the proposal constraints",
            run_visibility.check_run_visibility,
            args=(cc.arg("code"),),
            fields={"run_code": "code"},
            mutating=False,
            kind="report",
            permission="read",
            exit_code=cc.exit_unless("ok"),
        ),
        cc.Command(
            "schedule",
            "night schedule for a site on a UTC date",
            schedule.night_schedule,
            args=(
                cc.arg("--site", required=True, dest="site_code"),
                cc.arg("--date", required=True, dest="on_date"),
            ),
            fields={"site_code": "site_code", "on_date": "on_date"},
            mutating=False,
            kind="report",
            permission="read",
        ),
    )
