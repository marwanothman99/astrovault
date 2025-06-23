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
from astrovault import cli_common as cc
from astrovault.vocab_optics import (
    CLEANING_METHODS,
    MIRROR_COATINGS,
    MIRROR_DEFAULT_RECOAT_THRESHOLD_BPS,
    MIRROR_EVENTS,
    MIRROR_ROLES,
    MIRROR_SUBSTRATES,
)

_MIRROR = cc.req("--mirror", "mirror_code")
_AT = cc.opt("--at")
_EVENT_COATING = cc.choice("--coating", MIRROR_COATINGS)
_EVENT_REFLECTIVITY = cc.int_arg("--reflectivity-bps", dest="reflectivity_bps")
_THRESHOLD = cc.int_arg(
    "--threshold-bps", dest="threshold_bps", default=MIRROR_DEFAULT_RECOAT_THRESHOLD_BPS
)
_CLEANING_ARGS = (
    cc.req("--cleaned-at", "cleaned_at"),
    cc.choice("--method", CLEANING_METHODS, required=True),
    cc.int_arg("--before-bps", required=True, dest="reflectivity_before_bps"),
    cc.int_arg("--after-bps", required=True, dest="reflectivity_after_bps"),
    cc.staff_arg(required=False, flag="--operator", dest="operator_staff_code"),
    cc.NOTES,
)


def _event_command(name: str, help_text: str, *args: cc.Arg) -> cc.Command:
    """One mirror event verb; the event name is the command name."""
    return cc.code_mutate(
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
    cc.registry_group(
        subparsers,
        "mirror",
        "mirrors, coating lifecycle, degradation, recoat planning",
        cc.mutate(
            "create",
            "register a stored mirror for a telescope",
            mirrors.create_mirror,
            (
                cc.CODE,
                cc.telescope_arg(),
                cc.choice("--role", MIRROR_ROLES, required=True),
                cc.req("--diameter-m", "diameter_m"),
                cc.choice("--substrate", MIRROR_SUBSTRATES, required=True),
                cc.choice("--coating", MIRROR_COATINGS, required=True),
                cc.req("--coated-on", "coated_on"),
                cc.int_arg("--reflectivity-bps", required=True, dest="reflectivity_bps"),
                cc.NOTES,
            ),
        ),
        cc.row_command(
            "show",
            "show one mirror with predicted reflectivity",
            mirrors.get_mirror,
            (cc.CODE, cc.opt("--as-of", "as_of")),
        ),
        cc.list_command(
            "mirrors",
            mirrors.list_mirrors,
            extra_args=(
                cc.telescope_arg(required=False),
                cc.choice("--role", MIRROR_ROLES),
                cc.choice("--coating", MIRROR_COATINGS),
                cc.choice("--substrate", MIRROR_SUBSTRATES),
            ),
        ),
        _event_command("install", "install a stored mirror in its telescope", _AT, cc.NOTES),
        _event_command("remove", "remove an installed mirror to storage", _AT, cc.NOTES),
        _event_command(
            "coat",
            "send to coating, or complete recoating with the result",
            _AT,
            _EVENT_COATING,
            _EVENT_REFLECTIVITY,
            cc.NOTES,
        ),
        _event_command(
            "inspect",
            "inspect, optionally recording measured reflectivity",
            _AT,
            _EVENT_REFLECTIVITY,
            cc.NOTES,
        ),
        cc.code_mutate(
            "retire", "retire a stored or in-coating mirror", mirrors.retire_mirror, cc.REASON
        ),
        cc.paged_command(
            "events",
            "list mirror events, newest first",
            mirror_events.list_mirror_events,
            (_MIRROR, cc.choice("--event", MIRROR_EVENTS)),
        ),
        cc.code_mutate(
            "clean",
            "record a cleaning with measured reflectivity either side",
            cleanings.record_cleaning,
            *_CLEANING_ARGS,
            fields={"mirror_code": "code"},
        ),
        cc.paged_command(
            "cleanings",
            "list a mirror's cleanings, newest first",
            cleanings.list_cleanings,
            (_MIRROR, cc.choice("--method", CLEANING_METHODS)),
        ),
        cc.read_command(
            "predict",
            "predicted reflectivity and recoat date on a date",
            mirror_reports.mirror_forecast,
            (cc.CODE, cc.opt("--on", "on_date"), _THRESHOLD),
        ),
        cc.partial_report(
            "train",
            "installed optic train combined reflectivity (exit 1 if weak)",
            mirror_reports.optic_train_report,
            (cc.telescope_arg(), cc.opt("--as-of", "as_of"), _THRESHOLD),
            paged=False,
        ),
        cc.partial_report(
            "recoat-due",
            "mirrors due for recoating (exit 1 while any are due)",
            mirror_reports.recoat_due_report,
            (
                cc.telescope_arg(required=False),
                _THRESHOLD,
                cc.opt("--as-of", "as_of"),
                cc.int_arg("--horizon-days", dest="horizon_days", default=0),
            ),
        ),
    )


def _cleanings(subparsers: Any) -> None:
    cc.registry_group(
        subparsers,
        "cleaning",
        "mirror cleanings with measured reflectivity gain",
        cc.mutate(
            "record",
            "record a cleaning with measured reflectivity either side",
            cleanings.record_cleaning,
            (_MIRROR, *_CLEANING_ARGS),
        ),
        cc.row_command(
            "show",
            "show one cleaning with gain and model prediction",
            cleanings.get_cleaning,
            (cc.ID,),
            fields={"cleaning_id": "id"},
        ),
        cc.report_command(
            "effectiveness",
            "cleaning gain history per mirror, worst mean first",
            cleanings.cleaning_effectiveness_report,
            (cc.opt("--mirror", "mirror_code"),),
        ),
        cc.paged_command(
            "list",
            "list cleanings, newest first",
            cleanings.list_cleanings,
            (
                cc.opt("--mirror", "mirror_code"),
                cc.choice("--method", CLEANING_METHODS),
                cc.staff_arg(required=False, flag="--operator", dest="operator_staff_code"),
            ),
        ),
    )
