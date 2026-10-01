"""CLI declarations for the ``antenna`` and ``array`` groups.

Declarations only; domain rules live in ``radio_antennas``,
``radio_arrays``, and ``radio_uv``. Hardware declaration is
``registry-write`` work: declaring a dish, its surveyed
position, or an array's membership changes what every later
coverage report believes, so it sits with the other registry
mutations rather than with observing. Exact quantities are
declared in both spellings -- decimal text and integer
milli-units -- as one shared tuple per quantity, so a flag
cannot mean one dest on create and another on update. The
uv-coverage report declares its partial exit beside the
command: fewer than two operational antennas answers in full
and exits 1.

Group boundaries
----------------
Antenna and array are separate groups rather than one radio
hardware group because their lifecycles differ in cadence:
dishes are declared once and corrected rarely, while array
membership changes with observing seasons. Keeping the verbs
beside their noun also keeps help text honest -- ``array
uv-coverage`` reads as a question about an array, and the
partial exit belongs to that question. Nothing in either
group observes; the moment a command books time or judges
interference it belongs to the radio group and its scheduling
permission, so a registry operator can declare hardware
without holding the keys to tonight's programme.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import radio_antennas, radio_arrays, radio_uv
from astrovault import vocab_radio as vr

_DIAMETER_ARGS = (
    ca.opt("--diameter-m", "diameter_m"),
    ca.int_arg("--diameter-milli-m", dest="diameter_milli_m"),
)
_POSITION_ARGS = (
    ca.opt("--east-m", "east_m"),
    ca.int_arg("--east-milli-m", dest="east_milli_m"),
    ca.opt("--north-m", "north_m"),
    ca.int_arg("--north-milli-m", dest="north_milli_m"),
    ca.opt("--up-m", "up_m"),
    ca.int_arg("--up-milli-m", dest="up_milli_m"),
)
_ANTENNA_OPT = ca.req("--antenna", "antenna_code")
_ARRAY_FIELDS = {"array_code": "code"}


def _antenna_group(subparsers: Any) -> None:
    """Dish declaration, lifecycle, and surveyed-position correction."""
    cg.registry_group(
        subparsers,
        "antenna",
        "radio antennas and surveyed ENU positions",
        cmd.mutate(
            "create",
            "declare an antenna at a site with its ENU position",
            radio_antennas.create_antenna,
            (
                ca.CODE,
                ca.site_arg(),
                ca.NAME,
                ca.choice("--mount", vr.ANTENNA_MOUNTS, required=True),
                *_DIAMETER_ARGS,
                *_POSITION_ARGS,
                ca.arg("--status", choices=vr.ANTENNA_STATUSES, default="operational"),
                ca.NOTES,
            ),
        ),
        *cg.entity_commands(
            cg.Entity(
                "antenna",
                "antennas",
                radio_antennas.get_antenna,
                radio_antennas.list_antennas,
                vr.ANTENNA_STATUSES,
                radio_antennas.set_antenna_status,
                list_extra=(ca.site_arg(required=False), ca.choice("--mount", vr.ANTENNA_MOUNTS)),
            )
        ),
        cmd.mutate(
            "update",
            "correct name, mount, diameter, or surveyed position",
            radio_antennas.update_antenna,
            (
                ca.CODE,
                ca.opt("--name"),
                ca.choice("--mount", vr.ANTENNA_MOUNTS),
                *_DIAMETER_ARGS,
                *_POSITION_ARGS,
                ca.opt("--notes"),
            ),
        ),
    )


def _array_group(subparsers: Any) -> None:
    """Array declaration, membership, baselines, and uv coverage."""
    cg.registry_group(
        subparsers,
        "array",
        "antenna arrays, membership, baselines, and uv coverage",
        cmd.mutate(
            "create",
            "declare an antenna array",
            radio_arrays.create_array,
            (
                ca.CODE,
                ca.NAME,
                ca.arg("--status", choices=vr.ARRAY_STATUSES, default="operational"),
                ca.NOTES,
            ),
        ),
        *cg.entity_commands(
            cg.Entity(
                "antenna array",
                "antenna arrays",
                radio_arrays.get_array,
                radio_arrays.list_arrays,
                vr.ARRAY_STATUSES,
                radio_arrays.set_array_status,
            )
        ),
        cmd.mutate(
            "update",
            "correct the array name or notes",
            radio_arrays.update_array,
            (ca.CODE, ca.opt("--name"), ca.opt("--notes")),
        ),
        cmd.mutate(
            "add-antenna",
            "add an antenna to the array membership",
            radio_arrays.add_antenna,
            (ca.CODE, _ANTENNA_OPT, ca.NOTES),
        ),
        cmd.mutate(
            "remove-antenna",
            "remove an antenna from the array membership",
            radio_arrays.remove_antenna,
            (ca.CODE, _ANTENNA_OPT),
        ),
        cmd.paged_command(
            "members",
            "list array membership rows",
            radio_arrays.list_members,
            (ca.CODE,),
            fields=_ARRAY_FIELDS,
        ),
        cmd.report_command(
            "baselines",
            "every pair baseline with exact ENU differences and lengths",
            radio_arrays.baselines_report,
            (ca.CODE,),
        ),
        cmd.partial_report(
            "uv-coverage",
            "uv coverage metrics (exit 1 without two operational antennas)",
            radio_uv.uv_coverage,
            (
                ca.CODE,
                ca.opt("--declination-deg", "declination_deg"),
                ca.int_arg("--declination-milli-deg", dest="declination_milli_deg"),
                ca.opt("--frequency-mhz", "frequency_mhz"),
                ca.int_arg("--frequency-milli-mhz", dest="frequency_milli_mhz"),
                ca.opt("--latitude-deg", "latitude_deg"),
                ca.int_arg("--latitude-milli-deg", dest="latitude_milli_deg"),
                ca.opt("--ha-start-hours", "ha_start_hours"),
                ca.int_arg("--ha-start-milli-hours", dest="ha_start_milli_hours"),
                ca.opt("--ha-end-hours", "ha_end_hours"),
                ca.int_arg("--ha-end-milli-hours", dest="ha_end_milli_hours"),
                ca.opt("--ha-step-hours", "ha_step_hours"),
                ca.int_arg("--ha-step-milli-hours", dest="ha_step_milli_hours"),
                ca.int_arg("--grid-size", dest="grid_size", default=vr.DEFAULT_GRID_SIZE),
            ),
            paged=False,
        ),
    )


def register_radio_hardware(subparsers: Any) -> None:
    """Register the antenna and array groups."""
    _antenna_group(subparsers)
    _array_group(subparsers)
