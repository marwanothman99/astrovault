"""CLI surface for cooling, network, and facility readiness.

Declarations only; domain rules live in ``cooling``, ``network``,
``network_transfer``, and ``facility``. Mutations declare the
``registry-write`` permission group. Partial answers exit 1 with the
full payload: the deviation report while any reading in range is out
of band, the SLA report while any link is below target (or has no
checks), readiness while a site is not ready, and the facility report
while any site is unready.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_common as cc
from astrovault import cooling, facility, network, network_transfer
from astrovault.vocab_facilities import (
    COOLING_KINDS,
    FACILITY_STATUSES,
    NETWORK_DEFAULT_EFFICIENCY_BPS,
    NETWORK_DEFAULT_SLA_TARGET_BPS,
)

_SITE_OPT = cc.site_arg(required=False)
_FROM_TO = (cc.opt("--from", "from_date"), cc.opt("--to", "to_date"))
_THROUGHPUT = cc.int_arg("--throughput-mbps", dest="throughput_mbps")
_EFFICIENCY = cc.int_arg(
    "--efficiency-bps", dest="efficiency_bps", default=NETWORK_DEFAULT_EFFICIENCY_BPS
)
_SLA_TARGET = cc.int_arg(
    "--sla-target-bps", dest="sla_target_bps", default=NETWORK_DEFAULT_SLA_TARGET_BPS
)


def register_facility_ops(subparsers: Any) -> None:
    _cooling(subparsers)
    _network(subparsers)
    _facility(subparsers)


def _cooling(subparsers: Any) -> None:
    cc.registry_group(
        subparsers,
        "cooling",
        "cooling systems, readings, and deviation",
        cc.mutate(
            "create",
            "create a cooling system for a site or instrument",
            cooling.create_cooling_system,
            (
                cc.CODE,
                _SITE_OPT,
                cc.instrument_arg(required=False),
                cc.choice("--kind", COOLING_KINDS, required=True),
                cc.req("--setpoint-c", "setpoint_c"),
                cc.opt("--tolerance-c", "tolerance_c"),
                cc.NOTES,
            ),
        ),
        *cc.entity_commands(
            "cooling system",
            "cooling systems",
            cooling.get_cooling_system,
            cooling.list_cooling_systems,
            FACILITY_STATUSES,
            cooling.set_cooling_system_status,
            list_extra=(
                _SITE_OPT,
                cc.instrument_arg(required=False),
                cc.choice("--kind", COOLING_KINDS),
            ),
        ),
        cc.mutate(
            "reading",
            "record a cooling temperature reading",
            cooling.record_cooling_reading,
            (
                cc.req("--system", "cooling_system_code"),
                cc.req("--recorded-at", "recorded_at"),
                cc.req("--temperature-c", "temperature_c"),
                cc.NOTES,
            ),
        ),
        cc.paged_command(
            "readings",
            "list cooling readings, newest first",
            cooling.list_cooling_readings,
            (cc.req("--system", "cooling_system_code"),),
        ),
        cc.report_command(
            "deviation",
            "deviation from setpoint (exit 1 while out of band in range)",
            cooling.cooling_deviation_report,
            (cc.opt("--system", "cooling_system_code"), *_FROM_TO),
            exit_code=cc.exit_unless("ok"),
        ),
    )


def _network(subparsers: Any) -> None:
    cc.registry_group(
        subparsers,
        "network",
        "network links, checks, SLA, and transfer estimates",
        cc.mutate(
            "create",
            "create a network link at a site",
            network.create_network_link,
            (
                cc.CODE,
                cc.site_arg(),
                cc.req("--provider"),
                cc.int_arg("--bandwidth-mbps", required=True, dest="bandwidth_mbps"),
                cc.NOTES,
            ),
        ),
        *cc.entity_commands(
            "network link",
            "network links",
            network.get_network_link,
            network.list_network_links,
            FACILITY_STATUSES,
            network.set_network_link_status,
            list_extra=(_SITE_OPT,),
        ),
        cc.mutate(
            "check",
            "record a link health check",
            network.record_link_check,
            (
                cc.req("--link", "network_link_code"),
                cc.req("--checked-at", "checked_at"),
                cc.choice("--result", ("ok", "failed"), required=True),
                cc.int_arg("--latency-milli-ms", required=True, dest="latency_milli_ms"),
                cc.int_arg("--packet-loss-bps", required=True, dest="packet_loss_bps"),
                cc.int_arg("--throughput-mbps", required=True, dest="throughput_mbps"),
                cc.NOTES,
            ),
            omit=("result",),
            derived={"ok": lambda a: a.result == "ok"},
        ),
        cc.paged_command(
            "checks",
            "list link checks, newest first",
            network.list_link_checks,
            (cc.req("--link", "network_link_code"),),
        ),
        cc.report_command(
            "sla",
            "SLA availability per link (exit 1 below target)",
            network.network_sla_report,
            (
                _SITE_OPT,
                *_FROM_TO,
                cc.int_arg(
                    "--target-bps",
                    dest="target_bps",
                    default=NETWORK_DEFAULT_SLA_TARGET_BPS,
                ),
            ),
            exit_code=cc.exit_unless("ok"),
        ),
        cc.read_command(
            "transfer",
            "estimate one transfer over a link (exact ceiling seconds)",
            network_transfer.transfer_estimate,
            (
                cc.req("--link", "network_link_code"),
                cc.int_arg("--bytes", dest="size_bytes"),
                cc.opt("--product", "product_code"),
                _THROUGHPUT,
                _EFFICIENCY,
            ),
        ),
        cc.read_command(
            "transfer-queue",
            "plan a sequential product replication queue over a link",
            network_transfer.transfer_queue_plan,
            (
                cc.req("--link", "network_link_code"),
                cc.arg(
                    "--product",
                    action="append",
                    default=None,
                    dest="product_codes_list",
                    help="product code to replicate (repeatable)",
                ),
                _THROUGHPUT,
                _EFFICIENCY,
            ),
            omit=("product_codes_list",),
            derived={"product_codes": lambda a: tuple(a.product_codes_list or ())},
        ),
    )


def _facility(subparsers: Any) -> None:
    cc.registry_group(
        subparsers,
        "facility",
        "facility readiness per site",
        cc.read_command(
            "readiness",
            "composite readiness for one site (exit 1 while not ready)",
            facility.facility_readiness,
            (cc.site_arg(), cc.opt("--at"), _SLA_TARGET),
            exit_code=cc.exit_unless("ready"),
        ),
        cc.read_command(
            "report",
            "readiness for every site (exit 1 while any site is unready)",
            facility.facility_report,
            (cc.opt("--at"), _SLA_TARGET),
            exit_code=cc.exit_unless("ok"),
        ),
    )
