"""CLI surface for telemetry channels/readings and alerts.

Declarations only. Partial answers exit 1 with the full payload: a
bulk ingest with any failed row, and a stale-channel report while any
channel is stale. The ``alert`` group also carries alert-packet
commands (``cli_microlensing.alert_packet_commands``): one alert
surface for telemetry alerts and sky-alert packets alike.
"""

from __future__ import annotations

import argparse
from typing import Any

from astrovault import alerts, telemetry, telemetry_ingest, telemetry_reports
from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import vocab_engineering as ve
from astrovault.cli_microlensing import alert_packet_commands
from astrovault.cli_safety import SCOPE_ARGS, SCOPE_FILTER_ARGS
from astrovault.safety_common import AssetScope
from astrovault.vocab_operations import INTERLOCK_TYPES

_CHANNEL = ca.req("--channel", "channel_code")


def _scope(args: argparse.Namespace) -> AssetScope:
    return AssetScope(args.scope_type, args.scope_code)


def register_telemetry(subparsers: Any) -> None:
    cg.safety_group(
        subparsers,
        "telemetry",
        "telemetry channels and readings",
        cmd.mutate(
            "create",
            "create a telemetry channel on a site, telescope, or instrument",
            telemetry.create_channel,
            (
                ca.CODE,
                *SCOPE_ARGS,
                ca.NAME,
                ca.choice("--unit", ve.TELEMETRY_UNITS, required=True),
                ca.req("--min-value", "min_value"),
                ca.req("--max-value", "max_value"),
                ca.opt("--warn-low", "warn_low"),
                ca.opt("--warn-high", "warn_high"),
                ca.opt("--crit-low", "crit_low"),
                ca.opt("--crit-high", "crit_high"),
                ca.int_arg("--sampling-seconds", dest="sampling_seconds", default=60),
                ca.NOTES,
            ),
            omit=("scope_type", "scope_code"),
            derived={"scope": _scope},
        ),
        cmd.show_command("telemetry channel", telemetry.get_channel),
        cmd.list_command(
            "telemetry channels",
            telemetry.list_channels,
            extra_args=(*SCOPE_FILTER_ARGS, ca.choice("--unit", ve.TELEMETRY_UNITS)),
        ),
        cmd.status_command(
            "telemetry channel",
            ve.TELEMETRY_CHANNEL_STATUSES,
            telemetry.set_channel_status,
            "safety",
        ),
        cmd.mutate(
            "record",
            "record one reading (breaches open/update an alert)",
            telemetry.record_reading,
            (
                _CHANNEL,
                ca.req("--recorded-at", "recorded_at"),
                ca.opt("--value"),
                ca.choice("--quality", ve.TELEMETRY_QUALITIES, dest="quality"),
                ca.int_arg("--value-milli", dest="value_milli"),
            ),
            derived={"quality": lambda a: a.quality or "good"},
            omit=("quality",),
        ),
        cmd.mutate_report(
            "ingest",
            "bulk-ingest readings from a CSV/JSON-lines file (exit 1 on row failures)",
            telemetry_ingest.ingest_readings,
            (
                ca.arg("path"),
                ca.choice("--format", telemetry_ingest.INGEST_FORMATS, dest="input_format"),
                ca.arg("--skip-invalid", action="store_true", dest="skip_invalid"),
                ca.arg("--dry-run", action="store_true", dest="dry_run"),
            ),
            exit_code=cmd.exit_if("failed"),
        ),
        cmd.paged_command(
            "readings",
            "list readings, newest first",
            telemetry.list_readings,
            (
                ca.opt("--channel", "channel_code"),
                ca.choice("--quality", ve.TELEMETRY_QUALITIES),
                ca.choice("--breach-level", ve.BREACH_LEVELS, dest="breach_level"),
            ),
        ),
        cmd.rows_command(
            "latest",
            "latest reading per channel",
            telemetry_reports.latest_readings,
            (ca.opt("--channel", "channel_code"),),
        ),
        cmd.read_command(
            "aggregate",
            "count/min/max/mean and breach counts for a channel",
            telemetry_reports.aggregate_readings,
            (
                _CHANNEL,
                ca.opt("--from", "from_date"),
                ca.opt("--to", "to_date"),
            ),
        ),
        cmd.read_command(
            "stale",
            "active channels with no reading within 3 sampling periods (exit 1 if any)",
            telemetry_reports.stale_channels,
            (
                ca.opt("--as-of", "as_of"),
                *ca.LIMIT_OFFSET_ARGS,
            ),
            exit_code=cmd.exit_if("stale_count"),
        ),
    )
    cg.safety_group(
        subparsers,
        "alert",
        "telemetry alerts and sky-alert packets",
        cmd.show_command("alert", alerts.get_alert),
        cmd.list_command(
            "alerts",
            alerts.list_alerts,
            extra_args=(
                ca.opt("--channel", "channel_code"),
                ca.choice("--severity", ve.ALERT_SEVERITIES),
            ),
        ),
        cmd.mutate(
            "acknowledge",
            "acknowledge an open alert",
            alerts.acknowledge_alert,
            (ca.CODE,),
        ),
        cmd.mutate(
            "resolve",
            "resolve an alert with a stated resolution",
            alerts.resolve_alert,
            (ca.CODE, ca.req("--resolution")),
        ),
        cmd.mutate(
            "engage-interlock",
            "explicitly engage an interlock for a critical alert",
            alerts.engage_interlock_for_alert,
            (
                ca.CODE,
                ca.req("--interlock", "interlock_code"),
                ca.choice("--type", INTERLOCK_TYPES, dest="interlock_type"),
                ca.REASON,
            ),
            derived={"interlock_type": lambda a: a.interlock_type or "manual-hold"},
            omit=("interlock_type",),
        ),
        *alert_packet_commands(),
    )
