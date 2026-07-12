"""CLI surface for mirrors and cleanings.

Declarations only; domain rules live in ``mirrors``, ``mirror_events``,
``mirror_reports``, and ``cleanings``. There is deliberately no generic
``mirror status`` command: status moves only through the event verbs
(install/remove/coat), cleaning, and retire, so the stored status
cannot drift from the log. ``mirror recoat-due`` is a partial answer
(exit 1) while any judged mirror is due, and ``mirror train`` exits 1
while a telescope has no installed primary or an installed mirror
sits below threshold, naming the weakest mirror either way.
``cleaning effectiveness`` is a plain report: it ranks mirrors by
mean measured cleaning gain, worst first, without failing, because
a cleaning history that no longer helps is planning information,
not an alarm. Mutations declare the ``registry-write`` permission
group.
"""

from __future__ import annotations

from typing import Any

from astrovault import cleanings, mirror_events, mirror_reports, mirrors
from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault.vocab_optics import (
    CLEANING_METHODS,
    MIRROR_COATINGS,
    MIRROR_DEFAULT_RECOAT_THRESHOLD_BPS,
    MIRROR_EVENTS,
    MIRROR_ROLES,
    MIRROR_SUBSTRATES,
)

_MIRROR = ca.req("--mirror", "mirror_code")
_AT = ca.opt("--at")
_EVENT_COATING = ca.choice("--coating", MIRROR_COATINGS)
_EVENT_REFLECTIVITY = ca.int_arg("--reflectivity-bps", dest="reflectivity_bps")
_THRESHOLD = ca.int_arg(
    "--threshold-bps", dest="threshold_bps", default=MIRROR_DEFAULT_RECOAT_THRESHOLD_BPS
)
_CLEANING_ARGS = (
    ca.req("--cleaned-at", "cleaned_at"),
    ca.choice("--method", CLEANING_METHODS, required=True),
    ca.int_arg("--before-bps", required=True, dest="reflectivity_before_bps"),
    ca.int_arg("--after-bps", required=True, dest="reflectivity_after_bps"),
    ca.staff_arg(required=False, flag="--operator", dest="operator_staff_code"),
    ca.NOTES,
)


def _event_command(name: str, help_text: str, *args: ca.Arg) -> cmd.Command:
    """One mirror event verb; the event name is the command name."""
    return cmd.code_mutate(
        name,
        help_text,
        mirror_events.record_mirror_event,
        *args,
        derived={"event": lambda _args, verb=name: verb},
    )


def register_mirrors(subparsers: Any) -> None:
    _mirrors(subparsers)
    _cleanings(subparsers)


def _mirrors(subparsers: Any) -> None:
    cg.registry_group(
        subparsers,
        "mirror",
        "mirrors, coating lifecycle, degradation, recoat planning",
        cmd.mutate(
            "create",
            "register a stored mirror for a telescope",
            mirrors.create_mirror,
            (
                ca.CODE,
                ca.telescope_arg(),
                ca.choice("--role", MIRROR_ROLES, required=True),
                ca.req("--diameter-m", "diameter_m"),
                ca.choice("--substrate", MIRROR_SUBSTRATES, required=True),
                ca.choice("--coating", MIRROR_COATINGS, required=True),
                ca.req("--coated-on", "coated_on"),
                ca.int_arg("--reflectivity-bps", required=True, dest="reflectivity_bps"),
                ca.NOTES,
            ),
        ),
        cmd.row_command(
            "show",
            "show one mirror with predicted reflectivity",
            mirrors.get_mirror,
            (ca.CODE, ca.opt("--as-of", "as_of")),
        ),
        cmd.list_command(
            "mirrors",
            mirrors.list_mirrors,
            extra_args=(
                ca.telescope_arg(required=False),
                ca.choice("--role", MIRROR_ROLES),
                ca.choice("--coating", MIRROR_COATINGS),
                ca.choice("--substrate", MIRROR_SUBSTRATES),
            ),
        ),
        _event_command("install", "install a stored mirror in its telescope", _AT, ca.NOTES),
        _event_command("remove", "remove an installed mirror to storage", _AT, ca.NOTES),
        _event_command(
            "coat",
            "send to coating, or complete recoating with the result",
            _AT,
            _EVENT_COATING,
            _EVENT_REFLECTIVITY,
            ca.NOTES,
        ),
        _event_command(
            "inspect",
            "inspect, optionally recording measured reflectivity",
            _AT,
            _EVENT_REFLECTIVITY,
            ca.NOTES,
        ),
        cmd.code_mutate(
            "retire", "retire a stored or in-coating mirror", mirrors.retire_mirror, ca.REASON
        ),
        cmd.paged_command(
            "events",
            "list mirror events, newest first",
            mirror_events.list_mirror_events,
            (_MIRROR, ca.choice("--event", MIRROR_EVENTS)),
        ),
        cmd.code_mutate(
            "clean",
            "record a cleaning with measured reflectivity either side",
            cleanings.record_cleaning,
            *_CLEANING_ARGS,
            fields={"mirror_code": "code"},
        ),
        cmd.paged_command(
            "cleanings",
            "list a mirror's cleanings, newest first",
            cleanings.list_cleanings,
            (_MIRROR, ca.choice("--method", CLEANING_METHODS)),
        ),
        cmd.read_command(
            "predict",
            "predicted reflectivity and recoat date on a date",
            mirror_reports.mirror_forecast,
            (ca.CODE, ca.opt("--on", "on_date"), _THRESHOLD),
        ),
        cmd.partial_report(
            "train",
            "installed optic train combined reflectivity (exit 1 if weak)",
            mirror_reports.optic_train_report,
            (ca.telescope_arg(), ca.opt("--as-of", "as_of"), _THRESHOLD),
            paged=False,
        ),
        cmd.partial_report(
            "recoat-due",
            "mirrors due for recoating (exit 1 while any are due)",
            mirror_reports.recoat_due_report,
            (
                ca.telescope_arg(required=False),
                _THRESHOLD,
                ca.opt("--as-of", "as_of"),
                ca.int_arg("--horizon-days", dest="horizon_days", default=0),
            ),
        ),
    )


def _cleanings(subparsers: Any) -> None:
    cg.registry_group(
        subparsers,
        "cleaning",
        "mirror cleanings with measured reflectivity gain",
        cmd.mutate(
            "record",
            "record a cleaning with measured reflectivity either side",
            cleanings.record_cleaning,
            (_MIRROR, *_CLEANING_ARGS),
        ),
        cmd.row_command(
            "show",
            "show one cleaning with gain and model prediction",
            cleanings.get_cleaning,
            (ca.ID,),
            fields={"cleaning_id": "id"},
        ),
        cmd.report_command(
            "effectiveness",
            "cleaning gain history per mirror, worst mean first",
            cleanings.cleaning_effectiveness_report,
            (ca.opt("--mirror", "mirror_code"),),
        ),
        cmd.paged_command(
            "list",
            "list cleanings, newest first",
            cleanings.list_cleanings,
            (
                ca.opt("--mirror", "mirror_code"),
                ca.choice("--method", CLEANING_METHODS),
                ca.staff_arg(required=False, flag="--operator", dest="operator_staff_code"),
            ),
        ),
    )
