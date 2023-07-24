"""CLI surface for targets and observing runs (declarations only)."""

from __future__ import annotations

from typing import Any

from astrovault import run_lifecycle, run_targets, runs, schedule, targets
from astrovault.cli_common import (
    Command,
    add_group,
    arg,
    list_command,
    paged_command,
    show_command,
    status_command,
)
from astrovault.declarations import (
    RUN_STATUSES,
    RUN_TARGET_PRIORITIES,
    RUN_TARGET_STATUSES,
    TARGET_OBJECT_TYPES,
    TARGET_STATUSES,
)


def register_observing(subparsers: Any) -> None:
    add_group(
        subparsers,
        "target",
        "observing targets",
        Command(
            "create",
            "register a target",
            targets.create_target,
            args=(
                arg("code"),
                arg("--name", required=True),
                arg(
                    "--object-type", required=True, choices=TARGET_OBJECT_TYPES, dest="object_type"
                ),
                arg("--ra-deg", type=float, default=None, dest="ra_deg"),
                arg("--dec-deg", type=float, default=None, dest="dec_deg"),
                arg(
                    "--ra", default=None, dest="ra_sexagesimal", help="right ascension HH:MM:SS.ss"
                ),
                arg(
                    "--dec", default=None, dest="dec_sexagesimal", help="declination [+-]DD:MM:SS.s"
                ),
                arg("--magnitude", type=float, default=None),
                arg("--catalogue", default=""),
                arg("--notes", default=""),
            ),
        ),
        show_command("target", targets.get_target),
        list_command(
            "targets",
            targets.list_targets,
            extra_args=(
                arg("--object-type", default=None, choices=TARGET_OBJECT_TYPES, dest="object_type"),
            ),
            fields={"object_type": "object_type"},
        ),
        status_command("target", TARGET_STATUSES, targets.set_target_status),
    )
    _runs(subparsers)


def _runs(subparsers: Any) -> None:
    add_group(
        subparsers,
        "run",
        "observing runs",
        Command(
            "create",
            "schedule an observing run against an allocation",
            runs.create_run,
            args=(
                arg("code"),
                arg("--allocation", type=int, required=True, dest="allocation_id"),
                arg("--telescope", required=True, dest="telescope_code"),
                arg("--instrument", default=None, dest="instrument_code"),
                arg("--observer", required=True, dest="observer_code"),
                arg("--starts-at", required=True, dest="starts_at"),
                arg("--ends-at", required=True, dest="ends_at"),
                arg("--notes", default=""),
            ),
        ),
        show_command("run", runs.get_run),
        paged_command(
            "list",
            "list observing runs",
            runs.list_runs,
            args=(
                arg("--status", default=None, choices=RUN_STATUSES),
                arg("--telescope", default=None, dest="telescope_code"),
                arg("--observer", default=None, dest="observer_code"),
                arg("--allocation", type=int, default=None, dest="allocation_id"),
                arg("--search", default=None),
            ),
            fields={
                "status": "status",
                "telescope_code": "telescope_code",
                "observer_code": "observer_code",
                "allocation_id": "allocation_id",
                "search": "search",
            },
        ),
        Command("start", "start a scheduled run", run_lifecycle.start_run, args=(arg("code"),)),
        Command(
            "complete",
            "complete an in-progress run",
            run_lifecycle.complete_run,
            args=(
                arg("code"),
                arg("--actual-minutes", type=int, default=None, dest="actual_minutes"),
            ),
        ),
        Command("cancel", "cancel a run", run_lifecycle.cancel_run, args=(arg("code"),)),
        Command(
            "weather-lost",
            "mark a run lost to weather",
            run_lifecycle.weather_lost_run,
            args=(arg("code"),),
        ),
        Command(
            "add-target",
            "plan a target on a scheduled run",
            run_targets.add_run_target,
            args=(
                arg("code"),
                arg("--target", required=True, dest="target_code"),
                arg("--sequence", type=int, required=True),
                arg("--planned-minutes", type=int, required=True, dest="planned_minutes"),
                arg("--priority", default="normal", choices=RUN_TARGET_PRIORITIES),
            ),
            fields={
                "run_code": "code",
                "target_code": "target_code",
                "sequence": "sequence",
                "planned_minutes": "planned_minutes",
                "priority": "priority",
            },
        ),
        Command(
            "remove-target",
            "remove a target from a scheduled run's plan",
            run_targets.remove_run_target,
            args=(arg("code"), arg("--target", required=True, dest="target_code")),
            fields={"run_code": "code", "target_code": "target_code"},
        ),
        Command(
            "list-targets",
            "list a run's target plan in sequence order",
            run_targets.list_run_targets,
            args=(arg("code"),),
            fields={"run_code": "code"},
            mutating=False,
            kind="rows",
        ),
        Command(
            "reorder-targets",
            "reorder a scheduled run's target plan",
            run_targets.reorder_run_targets,
            args=(arg("code"), arg("--order", required=True, help="comma-separated target codes")),
            fields={"run_code": "code", "order": "order"},
            kind="rows",
        ),
        Command(
            "mark-target",
            "mark a planned target observed or skipped",
            run_targets.mark_run_target,
            args=(
                arg("code"),
                arg("--target", required=True, dest="target_code"),
                arg("status", choices=RUN_TARGET_STATUSES),
            ),
            fields={"run_code": "code", "target_code": "target_code", "status": "status"},
        ),
        Command(
            "schedule",
            "night schedule for a site on a UTC date",
            schedule.night_schedule,
            args=(
                arg("--site", required=True, dest="site_code"),
                arg("--date", required=True, dest="on_date"),
            ),
            fields={"site_code": "site_code", "on_date": "on_date"},
            mutating=False,
            kind="data",
        ),
    )
