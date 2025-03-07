"""CLI surface for telemetry channels/readings and alerts.

Declarations only. Partial answers exit 1 with the full payload: a
bulk ingest with any failed row, and a stale-channel report while any
channel is stale.
"""

from __future__ import annotations

import argparse
from typing import Any

from astrovault import alerts, telemetry, telemetry_ingest, telemetry_reports
from astrovault import cli_common as cc
from astrovault.cli_safety import SCOPE_ARGS, SCOPE_FILTER_ARGS
from astrovault.declarations_engineering import (
    ALERT_SEVERITIES,
    BREACH_LEVELS,
    TELEMETRY_CHANNEL_STATUSES,
    TELEMETRY_QUALITIES,
    TELEMETRY_UNITS,
)
from astrovault.declarations_operations import INTERLOCK_TYPES
from astrovault.safety_common import AssetScope

_CHANNEL = cc.req("--channel", "channel_code")


def _scope(args: argparse.Namespace) -> AssetScope:
    return AssetScope(args.scope_type, args.scope_code)


def register_telemetry(subparsers: Any) -> None:
    cc.safety_group(
        subparsers,
        "telemetry",
        "telemetry channels and readings",
        cc.mutate(
            "create",
            "create a telemetry channel on a site, telescope, or instrument",
            telemetry.create_channel,
            (
                cc.CODE,
                *SCOPE_ARGS,
                cc.NAME,
                cc.choice("--unit", TELEMETRY_UNITS, required=True),
                cc.req("--min-value", "min_value"),
                cc.req("--max-value", "max_value"),
                cc.opt("--warn-low", "warn_low"),
                cc.opt("--warn-high", "warn_high"),
                cc.opt("--crit-low", "crit_low"),
                cc.opt("--crit-high", "crit_high"),
                cc.int_arg("--sampling-seconds", dest="sampling_seconds", default=60),
                cc.NOTES,
            ),
            omit=("scope_type", "scope_code"),
            derived={"scope": _scope},
        ),
        cc.show_command("telemetry channel", telemetry.get_channel),
        cc.list_command(
            "telemetry channels",
            telemetry.list_channels,
            extra_args=(*SCOPE_FILTER_ARGS, cc.choice("--unit", TELEMETRY_UNITS)),
        ),
        cc.status_command(
            "telemetry channel",
            TELEMETRY_CHANNEL_STATUSES,
            telemetry.set_channel_status,
            "safety",
        ),
        cc.mutate(
            "record",
            "record one reading (breaches open/update an alert)",
            telemetry.record_reading,
            (
                _CHANNEL,
                cc.req("--recorded-at", "recorded_at"),
                cc.opt("--value"),
                cc.choice("--quality", TELEMETRY_QUALITIES, dest="quality"),
                cc.int_arg("--value-milli", dest="value_milli"),
            ),
            derived={"quality": lambda a: a.quality or "good"},
            omit=("quality",),
        ),
        cc.mutate_report(
            "ingest",
            "bulk-ingest readings from a CSV/JSON-lines file (exit 1 on row failures)",
            telemetry_ingest.ingest_readings,
            (
                cc.arg("path"),
                cc.choice("--format", telemetry_ingest.INGEST_FORMATS, dest="input_format"),
                cc.arg("--skip-invalid", action="store_true", dest="skip_invalid"),
                cc.arg("--dry-run", action="store_true", dest="dry_run"),
            ),
            exit_code=cc.exit_if("failed"),
        ),
        cc.paged_command(
            "readings",
            "list readings, newest first",
            telemetry.list_readings,
            (
                cc.opt("--channel", "channel_code"),
                cc.choice("--quality", TELEMETRY_QUALITIES),
                cc.choice("--breach-level", BREACH_LEVELS, dest="breach_level"),
            ),
        ),
        cc.rows_command(
            "latest",
            "latest reading per channel",
            telemetry_reports.latest_readings,
            (cc.opt("--channel", "channel_code"),),
        ),
        cc.read_command(
            "aggregate",
            "count/min/max/mean and breach counts for a channel",
            telemetry_reports.aggregate_readings,
            (
                _CHANNEL,
                cc.opt("--from", "from_date"),
                cc.opt("--to", "to_date"),
            ),
        ),
        cc.read_command(
            "stale",
            "active channels with no reading within 3 sampling periods (exit 1 if any)",
            telemetry_reports.stale_channels,
            (
                cc.opt("--as-of", "as_of"),
                *cc.LIMIT_OFFSET_ARGS,
            ),
            exit_code=cc.exit_if("stale_count"),
        ),
    )
    cc.safety_group(
        subparsers,
        "alert",
        "telemetry alerts",
        cc.show_command("alert", alerts.get_alert),
        cc.list_command(
            "alerts",
            alerts.list_alerts,
            extra_args=(
                cc.opt("--channel", "channel_code"),
                cc.choice("--severity", ALERT_SEVERITIES),
            ),
        ),
        cc.mutate(
            "acknowledge",
            "acknowledge an open alert",
            alerts.acknowledge_alert,
            (cc.CODE,),
        ),
        cc.mutate(
            "resolve",
            "resolve an alert with a stated resolution",
            alerts.resolve_alert,
            (cc.CODE, cc.req("--resolution")),
        ),
        cc.mutate(
            "engage-interlock",
            "explicitly engage an interlock for a critical alert",
            alerts.engage_interlock_for_alert,
            (
                cc.CODE,
                cc.req("--interlock", "interlock_code"),
                cc.choice("--type", INTERLOCK_TYPES, dest="interlock_type"),
                cc.REASON,
            ),
            derived={"interlock_type": lambda a: a.interlock_type or "manual-hold"},
            omit=("interlock_type",),
        ),
    )
