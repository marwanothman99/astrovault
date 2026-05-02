"""CLI surface for maintenance, interlocks, incidents, conditions.

Declarations only, like the other CLI modules. Partial answers exit 1
with the full payload: a blocking window that affects booked runs, a
maintenance-due report with overdue assets, and a conditions evaluation
that is not safe.
"""

from __future__ import annotations

import argparse
from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import (
    conditions,
    incidents,
    interlocks,
    maintenance,
    maintenance_reports,
    site_thresholds,
)
from astrovault import vocab_operations as vo
from astrovault.safety_common import AssetScope

SCOPE_ARGS = (
    ca.choice("--scope-type", vo.ASSET_SCOPES, required=True, dest="scope_type"),
    ca.req("--scope-code", "scope_code"),
)
SCOPE_FILTER_ARGS = (
    ca.choice("--scope-type", vo.ASSET_SCOPES, dest="scope_type"),
    ca.opt("--scope-code", "scope_code"),
)


def _scope(args: argparse.Namespace) -> AssetScope:
    return AssetScope(args.scope_type, args.scope_code)


def _scoped(
    name: str, help_text: str, func: Any, *args: ca.Arg, code: bool = True, **kwargs: Any
) -> cmd.Command:
    """A command taking an asset scope, built into one AssetScope kwarg."""
    lead = (ca.CODE,) if code else ()
    return cmd.mutate(
        name,
        help_text,
        func,
        (*lead, *SCOPE_ARGS, *args),
        omit=("scope_type", "scope_code"),
        derived={"scope": _scope},
        **kwargs,
    )


SITE_ARG = ca.site_arg()


def register_safety(subparsers: Any) -> None:
    _maintenance(subparsers)
    _interlocks(subparsers)
    _incidents(subparsers)
    _conditions(subparsers)


def _maintenance(subparsers: Any) -> None:
    cg.safety_group(
        subparsers,
        "maintenance",
        "maintenance windows",
        _scoped(
            "create",
            "plan a maintenance window (exit 1 if booked runs are affected)",
            maintenance.create_maintenance_window,
            ca.choice("--kind", vo.MAINTENANCE_KINDS, required=True),
            ca.STARTS_AT,
            ca.ENDS_AT,
            ca.DESCRIPTION,
            ca.opt("--assigned-to", "assigned_to"),
            ca.arg(
                "--no-blocks-scheduling",
                action="store_false",
                dest="blocks_scheduling",
                help="window does not refuse overlapping run creation",
            ),
            exit_code=cmd.exit_if("affected_run_codes"),
        ),
        cmd.show_command("maintenance window", maintenance.get_maintenance_window),
        cmd.list_command(
            "maintenance windows",
            maintenance.list_maintenance_windows,
            extra_args=(
                ca.choice("--kind", vo.MAINTENANCE_KINDS),
                *SCOPE_FILTER_ARGS,
                ca.opt("--assigned-to", "assigned_to"),
            ),
        ),
        cmd.status_command(
            "maintenance window",
            vo.MAINTENANCE_STATUSES,
            maintenance.set_maintenance_status,
            "safety",
        ),
        cmd.read_command(
            "due",
            "preventive-maintenance overdue report (exit 1 if any overdue)",
            maintenance_reports.maintenance_due,
            (ca.opt("--as-of", "as_of"), ca.int_arg("--interval-days", dest="interval_days")),
            exit_code=cmd.exit_if("overdue_count"),
        ),
        _scoped(
            "set-interval",
            "set one asset's preventive-maintenance interval in days",
            maintenance_reports.set_maintenance_interval,
            ca.int_arg("--days", required=True, dest="interval_days"),
            code=False,
        ),
    )


def _interlocks(subparsers: Any) -> None:
    cg.safety_group(
        subparsers,
        "interlock",
        "safety interlocks",
        _scoped(
            "engage",
            "engage a safety interlock (reason required)",
            interlocks.engage_interlock,
            ca.choice("--type", vo.INTERLOCK_TYPES, required=True, dest="interlock_type"),
            ca.req("--reason"),
        ),
        cmd.mutate(
            "release",
            "release an interlock (a different actor than the engager)",
            interlocks.release_interlock,
            (ca.CODE, ca.REASON),
        ),
        cmd.show_command("safety interlock", interlocks.get_interlock),
        cmd.list_command(
            "safety interlocks",
            interlocks.list_interlocks,
            extra_args=(
                ca.choice("--type", vo.INTERLOCK_TYPES, dest="interlock_type"),
                *SCOPE_FILTER_ARGS,
            ),
        ),
    )


def _incidents(subparsers: Any) -> None:
    cg.safety_group(
        subparsers,
        "incident",
        "incidents",
        _scoped(
            "create",
            "report an incident",
            incidents.create_incident,
            ca.choice("--severity", vo.INCIDENT_SEVERITIES, required=True),
            ca.req("--title"),
            ca.DESCRIPTION,
            ca.opt("--occurred-at", "occurred_at"),
            ca.opt("--maintenance-window", "maintenance_window_code"),
            ca.opt("--run", "run_code"),
            ca.opt("--assigned-staff", "assigned_staff_code"),
        ),
        cmd.show_command("incident", incidents.get_incident),
        cmd.list_command(
            "incidents",
            incidents.list_incidents,
            extra_args=(
                ca.choice("--severity", vo.INCIDENT_SEVERITIES),
                *SCOPE_FILTER_ARGS,
                ca.opt("--assigned-staff", "assigned_staff_code"),
            ),
        ),
        cmd.mutate(
            "assign",
            "assign an open incident to a staff member (or --clear)",
            incidents.assign_incident,
            (ca.CODE, ca.opt("--staff", "staff_code"), ca.arg("--clear", action="store_true")),
        ),
        cmd.mutate(
            "status",
            "change an incident status (resolving requires --resolution)",
            incidents.set_incident_status,
            (ca.CODE, ca.arg("status", choices=vo.INCIDENT_STATUSES), ca.text_arg("--resolution")),
        ),
        cmd.mutate_report(
            "escalate",
            "engage a manual hold and open emergency maintenance atomically",
            incidents.escalate_incident,
            (
                ca.CODE,
                ca.req("--interlock", "interlock_code"),
                ca.req("--window", "window_code"),
                ca.req("--window-starts-at", "window_starts_at"),
                ca.req("--window-ends-at", "window_ends_at"),
                ca.REASON,
            ),
        ),
    )


def _conditions(subparsers: Any) -> None:
    cg.safety_group(
        subparsers,
        "conditions",
        "environmental conditions",
        cmd.mutate(
            "add",
            "record an environmental reading (exact tenths)",
            conditions.record_reading,
            (
                SITE_ARG,
                ca.req("--recorded-at", "recorded_at"),
                ca.req("--temperature-c", "temperature_c"),
                ca.int_arg("--humidity", required=True, dest="humidity_percent"),
                ca.req("--wind-speed-ms", "wind_speed_ms"),
                ca.int_arg("--wind-direction", required=True, dest="wind_direction_deg"),
                ca.req("--pressure-hpa", "pressure_hpa"),
                ca.opt("--seeing-arcsec", "seeing_arcsec"),
                ca.int_arg("--cloud-cover", dest="cloud_cover_percent"),
            ),
        ),
        cmd.paged_command(
            "list",
            "list environmental readings, newest first",
            conditions.list_readings,
            (ca.site_arg(required=False),),
        ),
        cmd.rows_command(
            "latest",
            "latest reading per site",
            conditions.latest_readings_per_site,
        ),
        cmd.read_command(
            "thresholds",
            "show a site's safety thresholds (defaults if unconfigured)",
            site_thresholds.get_site_thresholds,
            (SITE_ARG,),
        ),
        cmd.mutate(
            "set-thresholds",
            "configure a site's safety thresholds",
            site_thresholds.set_site_thresholds,
            (
                SITE_ARG,
                ca.req("--max-wind-ms", "max_wind_ms"),
                ca.int_arg("--max-humidity", required=True, dest="max_humidity_percent"),
                ca.req("--min-temperature-c", "min_temperature_c"),
                ca.req("--max-temperature-c", "max_temperature_c"),
                ca.arg(
                    "--max-reading-age-minutes",
                    type=int,
                    default=180,
                    dest="max_reading_age_minutes",
                ),
            ),
        ),
        cmd.read_command(
            "evaluate",
            "evaluate site conditions (exit 1 unless safe)",
            site_thresholds.evaluate_conditions,
            (SITE_ARG, ca.opt("--at")),
            exit_code=cmd.exit_unless("safe"),
        ),
    )
