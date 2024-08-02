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
    cc.choice("--scope-type", ASSET_SCOPES, required=True, dest="scope_type"),
    cc.req("--scope-code", "scope_code"),
)
SCOPE_FILTER_ARGS = (
    cc.choice("--scope-type", ASSET_SCOPES, dest="scope_type"),
    cc.opt("--scope-code", "scope_code"),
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
            cc.choice("--kind", MAINTENANCE_KINDS, required=True),
            cc.STARTS_AT,
            cc.ENDS_AT,
            cc.DESCRIPTION,
            cc.opt("--assigned-to", "assigned_to"),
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
                cc.choice("--kind", MAINTENANCE_KINDS),
                *SCOPE_FILTER_ARGS,
                cc.opt("--assigned-to", "assigned_to"),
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
                cc.opt("--as-of", "as_of"),
                cc.int_arg("--interval-days", dest="interval_days"),
            ),
            exit_code=cc.exit_if("overdue_count"),
        ),
        _scoped(
            "set-interval",
            "set one asset's preventive-maintenance interval in days",
            maintenance_reports.set_maintenance_interval,
            cc.int_arg("--days", required=True, dest="interval_days"),
            code=False,
        ),
        permission="safety",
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
            cc.choice("--type", INTERLOCK_TYPES, required=True, dest="interlock_type"),
            cc.req("--reason"),
        ),
        cc.Command(
            "release",
            "release an interlock (a different actor than the engager)",
            interlocks.release_interlock,
            args=(cc.CODE, cc.REASON),
        ),
        cc.show_command("safety interlock", interlocks.get_interlock),
        cc.list_command(
            "safety interlocks",
            interlocks.list_interlocks,
            extra_args=(
                cc.choice("--type", INTERLOCK_TYPES, dest="interlock_type"),
                *SCOPE_FILTER_ARGS,
            ),
        ),
        permission="safety",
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
            cc.choice("--severity", INCIDENT_SEVERITIES, required=True),
            cc.req("--title"),
            cc.DESCRIPTION,
            cc.opt("--occurred-at", "occurred_at"),
            cc.opt("--maintenance-window", "maintenance_window_code"),
            cc.opt("--run", "run_code"),
            cc.opt("--assigned-staff", "assigned_staff_code"),
        ),
        cc.show_command("incident", incidents.get_incident),
        cc.list_command(
            "incidents",
            incidents.list_incidents,
            extra_args=(
                cc.choice("--severity", INCIDENT_SEVERITIES),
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
        ),
        cc.Command(
            "status",
            "change an incident status (resolving requires --resolution)",
            incidents.set_incident_status,
            args=(
                cc.CODE,
                cc.arg("status", choices=INCIDENT_STATUSES),
                cc.text_arg("--resolution"),
            ),
        ),
        cc.Command(
            "escalate",
            "engage a manual hold and open emergency maintenance atomically",
            incidents.escalate_incident,
            args=(
                cc.CODE,
                cc.req("--interlock", "interlock_code"),
                cc.req("--window", "window_code"),
                cc.req("--window-starts-at", "window_starts_at"),
                cc.req("--window-ends-at", "window_ends_at"),
                cc.REASON,
            ),
            kind="report",
        ),
        permission="safety",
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
                cc.req("--recorded-at", "recorded_at"),
                cc.req("--temperature-c", "temperature_c"),
                cc.int_arg("--humidity", required=True, dest="humidity_percent"),
                cc.req("--wind-speed-ms", "wind_speed_ms"),
                cc.int_arg("--wind-direction", required=True, dest="wind_direction_deg"),
                cc.req("--pressure-hpa", "pressure_hpa"),
                cc.opt("--seeing-arcsec", "seeing_arcsec"),
                cc.int_arg("--cloud-cover", dest="cloud_cover_percent"),
            ),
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
                cc.req("--max-wind-ms", "max_wind_ms"),
                cc.int_arg("--max-humidity", required=True, dest="max_humidity_percent"),
                cc.req("--min-temperature-c", "min_temperature_c"),
                cc.req("--max-temperature-c", "max_temperature_c"),
                cc.arg(
                    "--max-reading-age-minutes",
                    type=int,
                    default=180,
                    dest="max_reading_age_minutes",
                ),
            ),
        ),
        cc.read_command(
            "evaluate",
            "evaluate site conditions (exit 1 unless safe)",
            site_thresholds.evaluate_conditions,
            args=(
                SITE_ARG,
                cc.opt("--at"),
            ),
            exit_code=cc.exit_unless("safe"),
        ),
        permission="safety",
    )
