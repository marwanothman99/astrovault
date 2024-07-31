"""CLI surface for maintenance, interlocks, incidents, conditions.

Declarations only, like the other CLI modules. Partial answers exit 1
with the full payload: a blocking window that affects booked runs, a
maintenance-due report with overdue assets, and a conditions evaluation
that is not safe.
"""

from __future__ import annotations

import argparse
from typing import Any

from astrovault import cli_common as cc
from astrovault import (
    conditions,
    incidents,
    interlocks,
    maintenance,
    maintenance_reports,
    site_thresholds,
)
from astrovault.declarations import (
    ASSET_SCOPES,
    INCIDENT_SEVERITIES,
    INCIDENT_STATUSES,
    INTERLOCK_TYPES,
    MAINTENANCE_KINDS,
    MAINTENANCE_STATUSES,
)
from astrovault.safety_common import AssetScope

SCOPE_ARGS = (
    cc.arg("--scope-type", required=True, choices=ASSET_SCOPES, dest="scope_type"),
    cc.arg("--scope-code", required=True, dest="scope_code"),
)
SCOPE_FILTER_ARGS = (
    cc.arg("--scope-type", default=None, choices=ASSET_SCOPES, dest="scope_type"),
    cc.arg("--scope-code", default=None, dest="scope_code"),
)


def _scope(args: argparse.Namespace) -> AssetScope:
    return AssetScope(args.scope_type, args.scope_code)


def _scoped(
    name: str, help_text: str, func: Any, *args: cc.Arg, code: bool = True, **kwargs: Any
) -> cc.Command:
    """A command taking an asset scope, built into one AssetScope kwarg."""
    lead = (cc.CODE,) if code else ()
    return cc.Command(
        name,
        help_text,
        func,
        args=(*lead, *SCOPE_ARGS, *args),
        omit=("scope_type", "scope_code"),
        derived={"scope": _scope},
        **kwargs,
        permission="safety",
    )


SITE_ARG = cc.site_arg()


def register_safety(subparsers: Any) -> None:
    _maintenance(subparsers)
    _interlocks(subparsers)
    _incidents(subparsers)
    _conditions(subparsers)


def _maintenance(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "maintenance",
        "maintenance windows",
        _scoped(
            "create",
            "plan a maintenance window (exit 1 if booked runs are affected)",
            maintenance.create_maintenance_window,
            cc.arg("--kind", required=True, choices=MAINTENANCE_KINDS),
            cc.arg("--starts-at", required=True, dest="starts_at"),
            cc.arg("--ends-at", required=True, dest="ends_at"),
            cc.arg("--description", default=""),
            cc.arg("--assigned-to", default=None, dest="assigned_to"),
            cc.arg(
                "--no-blocks-scheduling",
                action="store_false",
                dest="blocks_scheduling",
                help="window does not refuse overlapping run creation",
            ),
            exit_code=cc.exit_if("affected_run_codes"),
        ),
        cc.show_command("maintenance window", maintenance.get_maintenance_window),
        cc.list_command(
            "maintenance windows",
            maintenance.list_maintenance_windows,
            extra_args=(
                cc.arg("--kind", default=None, choices=MAINTENANCE_KINDS),
                *SCOPE_FILTER_ARGS,
                cc.arg("--assigned-to", default=None, dest="assigned_to"),
            ),
        ),
        cc.status_command(
            "maintenance window", MAINTENANCE_STATUSES, maintenance.set_maintenance_status, "safety"
        ),
        cc.read_command(
            "due",
            "preventive-maintenance overdue report (exit 1 if any overdue)",
            maintenance_reports.maintenance_due,
            args=(
                cc.arg("--as-of", default=None, dest="as_of"),
                cc.arg("--interval-days", type=int, default=None, dest="interval_days"),
            ),
            exit_code=cc.exit_if("overdue_count"),
        ),
        _scoped(
            "set-interval",
            "set one asset's preventive-maintenance interval in days",
            maintenance_reports.set_maintenance_interval,
            cc.arg("--days", type=int, required=True, dest="interval_days"),
            code=False,
        ),
    )


def _interlocks(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "interlock",
        "safety interlocks",
        _scoped(
            "engage",
            "engage a safety interlock (reason required)",
            interlocks.engage_interlock,
            cc.arg("--type", required=True, choices=INTERLOCK_TYPES, dest="interlock_type"),
            cc.arg("--reason", required=True),
        ),
        cc.Command(
            "release",
            "release an interlock (a different actor than the engager)",
            interlocks.release_interlock,
            args=(cc.CODE, cc.arg("--reason", default="")),
            permission="safety",
        ),
        cc.show_command("safety interlock", interlocks.get_interlock),
        cc.list_command(
            "safety interlocks",
            interlocks.list_interlocks,
            extra_args=(
                cc.arg("--type", default=None, choices=INTERLOCK_TYPES, dest="interlock_type"),
                *SCOPE_FILTER_ARGS,
            ),
        ),
    )


def _incidents(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "incident",
        "incidents",
        _scoped(
            "create",
            "report an incident",
            incidents.create_incident,
            cc.arg("--severity", required=True, choices=INCIDENT_SEVERITIES),
            cc.arg("--title", required=True),
            cc.arg("--description", default=""),
            cc.arg("--occurred-at", default=None, dest="occurred_at"),
            cc.arg("--maintenance-window", default=None, dest="maintenance_window_code"),
            cc.arg("--run", default=None, dest="run_code"),
            cc.opt("--assigned-staff", "assigned_staff_code"),
        ),
        cc.show_command("incident", incidents.get_incident),
        cc.list_command(
            "incidents",
            incidents.list_incidents,
            extra_args=(
                cc.arg("--severity", default=None, choices=INCIDENT_SEVERITIES),
                *SCOPE_FILTER_ARGS,
                cc.opt("--assigned-staff", "assigned_staff_code"),
            ),
        ),
        cc.Command(
            "assign",
            "assign an open incident to a staff member (or --clear)",
            incidents.assign_incident,
            args=(
                cc.CODE,
                cc.opt("--staff", "staff_code"),
                cc.arg("--clear", action="store_true"),
            ),
            permission="safety",
        ),
        cc.Command(
            "status",
            "change an incident status (resolving requires --resolution)",
            incidents.set_incident_status,
            args=(
                cc.CODE,
                cc.arg("status", choices=INCIDENT_STATUSES),
                cc.arg("--resolution", default=""),
            ),
            permission="safety",
        ),
        cc.Command(
            "escalate",
            "engage a manual hold and open emergency maintenance atomically",
            incidents.escalate_incident,
            args=(
                cc.CODE,
                cc.arg("--interlock", required=True, dest="interlock_code"),
                cc.arg("--window", required=True, dest="window_code"),
                cc.arg("--window-starts-at", required=True, dest="window_starts_at"),
                cc.arg("--window-ends-at", required=True, dest="window_ends_at"),
                cc.arg("--reason", default=""),
            ),
            kind="report",
            permission="safety",
        ),
    )


def _conditions(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "conditions",
        "environmental conditions",
        cc.Command(
            "add",
            "record an environmental reading (exact tenths)",
            conditions.record_reading,
            args=(
                SITE_ARG,
                cc.arg("--recorded-at", required=True, dest="recorded_at"),
                cc.arg("--temperature-c", required=True, dest="temperature_c"),
                cc.arg("--humidity", type=int, required=True, dest="humidity_percent"),
                cc.arg("--wind-speed-ms", required=True, dest="wind_speed_ms"),
                cc.arg("--wind-direction", type=int, required=True, dest="wind_direction_deg"),
                cc.arg("--pressure-hpa", required=True, dest="pressure_hpa"),
                cc.arg("--seeing-arcsec", default=None, dest="seeing_arcsec"),
                cc.arg("--cloud-cover", type=int, default=None, dest="cloud_cover_percent"),
            ),
            permission="safety",
        ),
        cc.paged_command(
            "list",
            "list environmental readings, newest first",
            conditions.list_readings,
            args=(cc.site_arg(required=False),),
        ),
        cc.read_command(
            "latest",
            "latest reading per site",
            conditions.latest_readings_per_site,
            fields={},
            kind="rows",
        ),
        cc.read_command(
            "thresholds",
            "show a site's safety thresholds (defaults if unconfigured)",
            site_thresholds.get_site_thresholds,
            args=(SITE_ARG,),
        ),
        cc.Command(
            "set-thresholds",
            "configure a site's safety thresholds",
            site_thresholds.set_site_thresholds,
            args=(
                SITE_ARG,
                cc.arg("--max-wind-ms", required=True, dest="max_wind_ms"),
                cc.arg("--max-humidity", type=int, required=True, dest="max_humidity_percent"),
                cc.arg("--min-temperature-c", required=True, dest="min_temperature_c"),
                cc.arg("--max-temperature-c", required=True, dest="max_temperature_c"),
                cc.arg(
                    "--max-reading-age-minutes",
                    type=int,
                    default=180,
                    dest="max_reading_age_minutes",
                ),
            ),
            permission="safety",
        ),
        cc.read_command(
            "evaluate",
            "evaluate site conditions (exit 1 unless safe)",
            site_thresholds.evaluate_conditions,
            args=(
                SITE_ARG,
                cc.arg("--at", default=None),
            ),
            exit_code=cc.exit_unless("safe"),
        ),
    )
