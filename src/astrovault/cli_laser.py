"""CLI declarations for the ``guide-star`` and ``laser`` groups.

Declarations only; domain rules live in ``guide_stars``,
``laser_safety``, ``laser_gate``, and ``laser_propagation``.
Guide-star declaration is ``registry-write`` work. The laser group
declares ``safety``: shutter events, avoidance windows, and
propagation sessions are safety acts, and in strict-actor mode only
safety-officer and admin actors hold that permission -- which is
also what makes the segregated propagation approval meaningful,
since the approver must hold safety permission and differ from the
requester. The gate check and propagation log are reads; the check
declares its partial exit beside the command, exiting 1 while any
blocker stands with the full report printed either way.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import guide_stars, laser_gate, laser_propagation, laser_safety
from astrovault import vocab_ao as va

_MAGNITUDE_ARGS = (
    ca.opt("--magnitude", "magnitude"),
    ca.int_arg("--magnitude-milli", dest="magnitude_milli"),
)
_POWER_ARGS = (
    ca.opt("--power-w", "power_w"),
    ca.int_arg("--power-tenths-w", dest="power_tenths_w"),
)
_GUIDE_STAR_REQ = ca.req("--guide-star", "guide_star_code")
_GUIDE_STAR_OPT = ca.opt("--guide-star", "guide_star_code")
_WINDOW_ARGS = (ca.req("--starts-at", "starts_at"), ca.req("--ends-at", "ends_at"))


def _guide_star_group(subparsers: Any) -> None:
    """Natural and laser guide-star declaration and lifecycle."""
    cg.registry_group(
        subparsers,
        "guide-star",
        "natural and laser guide stars",
        cmd.mutate(
            "create",
            "declare a natural or laser guide star",
            guide_stars.create_guide_star,
            (
                ca.CODE,
                ca.choice("--kind", va.GUIDE_STAR_KINDS, required=True),
                ca.NAME,
                ca.target_arg(required=False),
                ca.opt("--system", "ao_system_code"),
                *_MAGNITUDE_ARGS,
                *_POWER_ARGS,
                ca.int_arg("--wavelength-nm", dest="wavelength_nm"),
                ca.arg("--status", choices=va.GUIDE_STAR_STATUSES, default="operational"),
                ca.NOTES,
            ),
        ),
        cmd.row_command(
            "show",
            "show one guide star with derived shutter and propagation log",
            guide_stars.guide_star_detail,
            (ca.CODE,),
        ),
        cmd.list_command(
            "guide stars",
            guide_stars.list_guide_stars,
            extra_args=(
                ca.choice("--kind", va.GUIDE_STAR_KINDS),
                ca.target_arg(required=False),
                ca.opt("--system", "ao_system_code"),
            ),
        ),
        cmd.mutate(
            "status",
            "change a guide star status",
            guide_stars.set_guide_star_status,
            (ca.CODE, ca.arg("status", choices=va.GUIDE_STAR_STATUSES)),
        ),
        cmd.mutate(
            "update",
            "correct name, magnitude, laser power or wavelength",
            guide_stars.update_guide_star,
            (
                ca.CODE,
                ca.opt("--name"),
                *_MAGNITUDE_ARGS,
                *_POWER_ARGS,
                ca.int_arg("--wavelength-nm", dest="wavelength_nm"),
                ca.opt("--notes"),
            ),
        ),
    )


def _shutter_commands() -> tuple[cmd.Command, ...]:
    """Shutter open/close events and the event log."""
    event_args = (_GUIDE_STAR_REQ, ca.opt("--at", "at"), ca.text_arg("--reason"), ca.NOTES)
    return (
        cmd.mutate(
            "shutter-open",
            "record a laser shutter opening",
            laser_safety.record_shutter_event,
            event_args,
            derived={"event": lambda _namespace: "opened"},
        ),
        cmd.mutate(
            "shutter-close",
            "record a laser shutter closing",
            laser_safety.record_shutter_event,
            event_args,
            derived={"event": lambda _namespace: "closed"},
        ),
        cmd.paged_command(
            "shutter-events",
            "list laser shutter events, newest first",
            laser_safety.list_shutter_events,
            (_GUIDE_STAR_OPT, ca.choice("--event", va.SHUTTER_EVENTS)),
        ),
    )


def _avoidance_commands() -> tuple[cmd.Command, ...]:
    """Aircraft avoidance windows: declare, inspect, cancel."""
    return (
        cmd.mutate(
            "avoidance-create",
            "declare an aircraft avoidance window at a site",
            laser_safety.create_avoidance_window,
            (ca.site_arg(), *_WINDOW_ARGS, ca.req("--reason", "reason"), ca.NOTES),
        ),
        cmd.row_command(
            "avoidance-show",
            "show one aircraft avoidance window",
            laser_safety.get_avoidance_window,
            (ca.ID,),
            fields={"window_id": "id"},
        ),
        cmd.paged_command(
            "avoidance-list",
            "list aircraft avoidance windows, oldest first",
            laser_safety.list_avoidance_windows,
            (ca.site_arg(required=False), ca.choice("--status", va.AVOIDANCE_STATUSES)),
        ),
        cmd.mutate(
            "avoidance-cancel",
            "cancel an active aircraft avoidance window",
            laser_safety.cancel_avoidance_window,
            (ca.ID,),
            fields={"window_id": "id"},
        ),
    )


def _propagation_commands() -> tuple[cmd.Command, ...]:
    """Propagation sessions, the gate check, and the exposure log."""
    return (
        cmd.mutate(
            "propagation-create",
            "request a laser propagation session",
            laser_propagation.create_propagation,
            (_GUIDE_STAR_REQ, *_WINDOW_ARGS, ca.NOTES),
        ),
        cmd.row_command(
            "propagation-show",
            "show one laser propagation session",
            laser_propagation.get_propagation,
            (ca.ID,),
            fields={"propagation_id": "id"},
        ),
        cmd.paged_command(
            "propagation-list",
            "list laser propagation sessions, oldest first",
            laser_propagation.list_propagations,
            (_GUIDE_STAR_OPT, ca.choice("--status", va.PROPAGATION_STATUSES)),
        ),
        cmd.mutate(
            "propagation-approve",
            "approve a planned propagation session (segregated)",
            laser_propagation.approve_propagation,
            (ca.ID,),
            fields={"propagation_id": "id"},
        ),
        cmd.mutate(
            "propagate",
            "complete an approved propagation if every safety gate passes",
            laser_propagation.propagate,
            (ca.ID,),
            fields={"propagation_id": "id"},
        ),
        cmd.mutate(
            "propagation-cancel",
            "cancel a planned or approved propagation session",
            laser_propagation.cancel_propagation,
            (ca.ID,),
            fields={"propagation_id": "id"},
        ),
        cmd.partial_report(
            "check",
            "laser propagation safety gate report (exit 1 while blocked)",
            laser_gate.check_propagation,
            (_GUIDE_STAR_REQ, *_WINDOW_ARGS),
            paged=False,
        ),
        cmd.read_command(
            "log",
            "completed laser propagation minutes per laser",
            laser_propagation.propagation_log,
            (
                _GUIDE_STAR_OPT,
                ca.opt("--system", "ao_system_code"),
                ca.site_arg(required=False),
            ),
        ),
    )


def register_laser(subparsers: Any) -> None:
    """Register the guide-star and laser groups."""
    _guide_star_group(subparsers)
    cg.safety_group(
        subparsers,
        "laser",
        "laser shutters, aircraft avoidance, and gated propagation",
        *_shutter_commands(),
        *_avoidance_commands(),
        *_propagation_commands(),
    )
