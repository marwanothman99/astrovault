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

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import cooling, facility, network, network_transfer
from astrovault.vocab_facilities import (
    COOLING_KINDS,
    FACILITY_STATUSES,
    NETWORK_DEFAULT_EFFICIENCY_BPS,
    NETWORK_DEFAULT_SLA_TARGET_BPS,
)

_SITE_OPT = ca.site_arg(required=False)
_COOLING_SYSTEM = ca.req("--system", "cooling_system_code")
_LINK = ca.req("--link", "network_link_code")
_RECORDED_AT = ca.req("--recorded-at", "recorded_at")
_FROM_TO = (ca.opt("--from", "from_date"), ca.opt("--to", "to_date"))
_THROUGHPUT = ca.int_arg("--throughput-mbps", dest="throughput_mbps")
_EFFICIENCY = ca.int_arg(
    "--efficiency-bps", dest="efficiency_bps", default=NETWORK_DEFAULT_EFFICIENCY_BPS
)
_SLA_TARGET = ca.int_arg(
    "--sla-target-bps", dest="sla_target_bps", default=NETWORK_DEFAULT_SLA_TARGET_BPS
)


def register_facility_ops(subparsers: Any) -> None:
    _cooling(subparsers)
    _network(subparsers)
    _facility(subparsers)


def _cooling(subparsers: Any) -> None:
    cg.system_group(
        subparsers,
        "cooling",
        "cooling systems, readings, and deviation",
        cmd.mutate(
            "create",
            "create a cooling system for a site or instrument",
            cooling.create_cooling_system,
            (
                ca.CODE,
                _SITE_OPT,
                ca.instrument_arg(required=False),
                ca.choice("--kind", COOLING_KINDS, required=True),
                ca.req("--setpoint-c", "setpoint_c"),
                ca.opt("--tolerance-c", "tolerance_c"),
                ca.NOTES,
            ),
        ),
        *cmd.reading_commands(
            record_name="reading",
            record_help="record a cooling temperature reading",
            record_func=cooling.record_cooling_reading,
            record_args=(
                _COOLING_SYSTEM,
                _RECORDED_AT,
                ca.req("--temperature-c", "temperature_c"),
                ca.NOTES,
            ),
            list_name="readings",
            list_help="list cooling readings, newest first",
            list_func=cooling.list_cooling_readings,
            list_args=(_COOLING_SYSTEM,),
        ),
        cmd.partial_report(
            "deviation",
            "deviation from setpoint (exit 1 while out of band in range)",
            cooling.cooling_deviation_report,
            (ca.opt("--system", "cooling_system_code"), *_FROM_TO),
        ),
        entity=cg.Entity(
            "cooling system",
            "cooling systems",
            cooling.get_cooling_system,
            cooling.list_cooling_systems,
            FACILITY_STATUSES,
            cooling.set_cooling_system_status,
            list_extra=(
                _SITE_OPT,
                ca.instrument_arg(required=False),
                ca.choice("--kind", COOLING_KINDS),
            ),
        ),
    )


def _network(subparsers: Any) -> None:
    cg.system_group(
        subparsers,
        "network",
        "network links, checks, SLA, and transfer estimates",
        cmd.mutate(
            "create",
            "create a network link at a site",
            network.create_network_link,
            (
                ca.CODE,
                ca.site_arg(),
                ca.req("--provider"),
                ca.int_arg("--bandwidth-mbps", required=True, dest="bandwidth_mbps"),
                ca.NOTES,
            ),
        ),
        *cmd.reading_commands(
            record_name="check",
            record_help="record a link health check",
            record_func=network.record_link_check,
            record_args=(
                _LINK,
                ca.req("--checked-at", "checked_at"),
                ca.choice("--result", ("ok", "failed"), required=True),
                ca.int_arg("--latency-milli-ms", required=True, dest="latency_milli_ms"),
                ca.int_arg("--packet-loss-bps", required=True, dest="packet_loss_bps"),
                ca.int_arg("--throughput-mbps", required=True, dest="throughput_mbps"),
                ca.NOTES,
            ),
            list_name="checks",
            list_help="list link checks, newest first",
            list_func=network.list_link_checks,
            list_args=(_LINK,),
            record_kwargs={
                "omit": ("result",),
                "derived": {"ok": lambda a: a.result == "ok"},
            },
        ),
        cmd.partial_report(
            "sla",
            "SLA availability per link (exit 1 below target)",
            network.network_sla_report,
            (
                _SITE_OPT,
                *_FROM_TO,
                ca.int_arg(
                    "--target-bps",
                    dest="target_bps",
                    default=NETWORK_DEFAULT_SLA_TARGET_BPS,
                ),
            ),
        ),
        cmd.read_command(
            "transfer",
            "estimate one transfer over a link (exact ceiling seconds)",
            network_transfer.transfer_estimate,
            (
                _LINK,
                ca.int_arg("--bytes", dest="size_bytes"),
                ca.opt("--product", "product_code"),
                _THROUGHPUT,
                _EFFICIENCY,
            ),
        ),
        cmd.read_command(
            "transfer-queue",
            "plan a sequential product replication queue over a link",
            network_transfer.transfer_queue_plan,
            (
                _LINK,
                ca.arg(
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
        entity=cg.Entity(
            "network link",
            "network links",
            network.get_network_link,
            network.list_network_links,
            FACILITY_STATUSES,
            network.set_network_link_status,
            list_extra=(_SITE_OPT,),
        ),
    )


def _facility(subparsers: Any) -> None:
    cg.registry_group(
        subparsers,
        "facility",
        "facility readiness per site",
        cmd.partial_report(
            "readiness",
            "composite readiness for one site (exit 1 while not ready)",
            facility.facility_readiness,
            (ca.site_arg(), ca.opt("--at"), _SLA_TARGET),
            key="ready",
            paged=False,
        ),
        cmd.partial_report(
            "report",
            "readiness for every site (exit 1 while any site is unready)",
            facility.facility_report,
            (ca.opt("--at"), _SLA_TARGET),
            paged=False,
        ),
    )
