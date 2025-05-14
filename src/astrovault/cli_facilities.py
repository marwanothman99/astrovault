"""CLI surface for enclosures and power (including outages).

Declarations only; domain rules live in ``enclosures``,
``enclosure_events``, ``power``, and ``outages``. Enclosure mutations
declare the ``safety`` permission group — opening a dome is a safety
act — while power mutations are ``registry-write``. The load report is
a partial answer (exit 1) while any system's latest reading overloads
its capacity.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_common as cc
from astrovault import enclosure_events, enclosures, outages, power
from astrovault.vocab_facilities import (
    ENCLOSURE_EVENTS,
    ENCLOSURE_KINDS,
    FACILITY_STATUSES,
    OUTAGE_CAUSES,
    POWER_KINDS,
)

_SITE_OPT = cc.site_arg(required=False)
_SYSTEM = cc.req("--system", "power_system_code")
_SYSTEM_OPT = cc.opt("--system", "power_system_code")
_AT = cc.opt("--at")
_RECORDED_AT = cc.req("--recorded-at", "recorded_at")
_AZIMUTH = cc.int_arg("--azimuth-milli-deg", dest="azimuth_milli_deg")
_AZIMUTH_REQ = cc.int_arg("--azimuth-milli-deg", required=True, dest="azimuth_milli_deg")
_EVENT_REASON = cc.text_arg("--reason", required=True)


def register_facilities(subparsers: Any) -> None:
    _enclosures(subparsers)
    _power(subparsers)


def _event_command(name: str, help_text: str, *args: cc.Arg) -> cc.Command:
    """One enclosure event verb; the event name is the command name."""
    return cc.code_mutate(
        name,
        help_text,
        enclosure_events.record_enclosure_event,
        *args,
        derived={"event": lambda _args, verb=name: verb},
    )


def _enclosures(subparsers: Any) -> None:
    cc.system_group(
        subparsers,
        "enclosure",
        "enclosures (domes, roll-offs, clamshells) and shutter events",
        cc.mutate(
            "create",
            "create an enclosure at a site",
            enclosures.create_enclosure,
            (
                cc.CODE,
                cc.site_arg(),
                cc.telescope_arg(required=False),
                cc.choice("--kind", ENCLOSURE_KINDS, required=True),
                cc.int_arg(
                    "--slew-rate-milli-deg-per-sec",
                    required=True,
                    dest="slew_rate_milli_deg_per_sec",
                ),
                cc.NOTES,
            ),
        ),
        _event_command(
            "open",
            "open the shutter (gated on interlocks and conditions)",
            _AT,
            _AZIMUTH,
            cc.REASON,
        ),
        _event_command(
            "close",
            "close the shutter (never gated)",
            _AT,
            _AZIMUTH,
            cc.REASON,
        ),
        _event_command(
            "rotate",
            "rotate to an azimuth (requires open)",
            _AT,
            _AZIMUTH_REQ,
            cc.REASON,
        ),
        _event_command(
            "fault",
            "record an enclosure fault (blocks open until cleared)",
            _AT,
            _EVENT_REASON,
        ),
        _event_command(
            "cleared",
            "clear the active enclosure fault",
            _AT,
            _EVENT_REASON,
        ),
        cc.paged_command(
            "events",
            "list enclosure events, newest first",
            enclosure_events.list_enclosure_events,
            (
                cc.req("--enclosure", "enclosure_code"),
                cc.choice("--event", ENCLOSURE_EVENTS),
            ),
        ),
        entity=cc.Entity(
            "enclosure",
            "enclosures",
            enclosures.get_enclosure,
            enclosures.list_enclosures,
            FACILITY_STATUSES,
            enclosures.set_enclosure_status,
            list_extra=(
                _SITE_OPT,
                cc.telescope_arg(required=False),
                cc.choice("--kind", ENCLOSURE_KINDS),
            ),
        ),
        permission="safety",
    )


def _power(subparsers: Any) -> None:
    cc.system_group(
        subparsers,
        "power",
        "power systems, readings, load, and outages",
        cc.mutate(
            "create",
            "create a power system at a site",
            power.create_power_system,
            (
                cc.CODE,
                cc.site_arg(),
                cc.choice("--kind", POWER_KINDS, required=True),
                cc.int_arg("--capacity-watts", required=True, dest="capacity_watts"),
                cc.NOTES,
            ),
        ),
        *cc.reading_commands(
            record_name="reading",
            record_help="record a power reading (overload is recorded, not refused)",
            record_func=power.record_power_reading,
            record_args=(
                _SYSTEM,
                _RECORDED_AT,
                cc.int_arg("--load-watts", required=True, dest="load_watts"),
                cc.int_arg("--voltage-tenths", required=True, dest="voltage_tenths"),
                cc.int_arg("--frequency-milli-hz", required=True, dest="frequency_milli_hz"),
                cc.NOTES,
            ),
            list_name="readings",
            list_help="list power readings, newest first",
            list_func=power.list_power_readings,
            list_args=(_SYSTEM,),
        ),
        cc.partial_report(
            "load",
            "load vs capacity per system (exit 1 while overloaded)",
            power.power_load_report,
            (_SITE_OPT, _AT),
        ),
        cc.mutate(
            "outage-create",
            "record a power outage at a site",
            outages.create_outage,
            (
                cc.CODE,
                cc.site_arg(),
                cc.req("--started-at", "started_at"),
                cc.opt("--ended-at", "ended_at"),
                cc.choice("--cause", OUTAGE_CAUSES, required=True),
                cc.arg(
                    "--system",
                    action="append",
                    default=None,
                    dest="power_system_codes_list",
                    help="affected power system code (repeatable)",
                ),
                cc.NOTES,
            ),
            omit=("power_system_codes_list",),
            derived={"power_system_codes": lambda a: tuple(a.power_system_codes_list or ())},
        ),
        cc.row_command(
            "outage-show",
            "show one outage with duration and interrupted runs",
            outages.get_outage,
            (cc.CODE, cc.opt("--as-of", "as_of")),
        ),
        cc.list_command(
            "outages",
            outages.list_outages,
            name="outage-list",
            extra_args=(_SITE_OPT, cc.choice("--cause", OUTAGE_CAUSES)),
        ),
        cc.code_mutate(
            "outage-end",
            "end an ongoing outage",
            outages.end_outage,
            cc.opt("--ended-at", "ended_at"),
            cc.choice("--cause", OUTAGE_CAUSES),
        ),
        entity=cc.Entity(
            "power system",
            "power systems",
            power.get_power_system,
            power.list_power_systems,
            FACILITY_STATUSES,
            power.set_power_system_status,
            list_extra=(_SITE_OPT, cc.choice("--kind", POWER_KINDS)),
        ),
    )
