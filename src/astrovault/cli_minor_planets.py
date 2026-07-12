"""CLI declarations for ``minor-planet`` and ``occultation``.

Declarations only; domain rules live in ``minor_planets``,
``minor_planet_ephemeris``, ``occultations``, and
``occultation_chords``. Catalogue mutations declare
``registry-write``; occultation events and reports are
observing-programme actions under ``scheduling``. Position
and ephemeris exit partial for a lost object (and an
ephemeris with no observable row from the named site);
chord-fit exits partial while no circle can be stated or
inconsistent negatives stand.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import minor_planet_ephemeris as ephemeris
from astrovault import minor_planets, occultation_chords, occultations
from astrovault import vocab_minor_planets as vm

_ELEMENT_ARGS = (
    ca.opt("--semi-major-axis", "semi_major_axis"),
    ca.int_arg("--a-milli-au", dest="a_milli_au"),
    ca.opt("--eccentricity"),
    ca.int_arg("--e-micro", dest="e_micro"),
    ca.opt("--inclination"),
    ca.int_arg("--i-milli-deg", dest="i_milli_deg"),
    ca.opt("--node"),
    ca.int_arg("--node-milli-deg", dest="node_milli_deg"),
    ca.opt("--perihelion"),
    ca.int_arg("--peri-milli-deg", dest="peri_milli_deg"),
    ca.opt("--mean-anomaly", "mean_anomaly"),
    ca.int_arg("--mean-anomaly-milli-deg", dest="mean_anomaly_milli_deg"),
    ca.opt("--epoch"),
    ca.int_arg("--epoch-micro-year", dest="epoch_micro_year"),
    ca.opt("--h-magnitude", "h_magnitude"),
    ca.int_arg("--h-milli", dest="h_milli"),
)
_VELOCITY_ARGS = (
    ca.opt("--shadow-velocity", "shadow_velocity"),
    ca.int_arg("--shadow-velocity-milli-km-s", dest="shadow_velocity_milli_km_s"),
)
_PROBABILITY_ARGS = (
    ca.opt("--probability"),
    ca.int_arg("--probability-bps", dest="probability_bps"),
)
_NOTES_OPT = ca.opt("--notes")


def _minor_planet_group(subparsers: Any) -> None:
    """Catalogue, position, and ephemeris commands."""
    cg.registry_group(
        subparsers,
        "minor-planet",
        "minor planet catalogue, positions, and ephemerides",
        cmd.mutate(
            "create",
            "record a minor planet with orbital elements",
            minor_planets.create_minor_planet,
            (
                ca.CODE,
                ca.req("--designation"),
                ca.text_arg("--name"),
                ca.arg(
                    "--status",
                    choices=vm.MINOR_PLANET_STATUSES,
                    default="unnumbered",
                    dest="status",
                ),
                *_ELEMENT_ARGS,
                ca.NOTES,
            ),
        ),
        cmd.show_command("minor planet", minor_planets.get_minor_planet),
        cmd.list_command("minor planets", minor_planets.list_minor_planets),
        cmd.status_command(
            "minor planet", vm.MINOR_PLANET_STATUSES, minor_planets.set_minor_planet_status
        ),
        cmd.mutate(
            "update",
            "correct elements (as a set) or identity fields",
            minor_planets.update_minor_planet,
            (
                ca.CODE,
                ca.opt("--designation"),
                ca.opt("--name"),
                *_ELEMENT_ARGS,
                _NOTES_OPT,
            ),
        ),
        cmd.partial_report(
            "position",
            "geocentric position at an instant (exit 1 if lost)",
            ephemeris.minor_planet_position,
            (ca.CODE, ca.req("--at"), ca.site_arg(required=False)),
            paged=False,
        ),
        cmd.partial_report(
            "ephemeris",
            "positions over a date range (exit 1 if lost/unobservable)",
            ephemeris.minor_planet_ephemeris,
            (
                ca.CODE,
                ca.req("--from-date", "from_date"),
                ca.req("--to-date", "to_date"),
                ca.int_arg("--step-days", dest="step_days"),
                ca.site_arg(required=False),
                ca.opt("--min-altitude-deg", "min_altitude_deg"),
            ),
            paged=False,
        ),
    )


def _occultation_group(subparsers: Any) -> None:
    """Predicted events, station reports, and chord fitting."""
    cg.scheduling_group(
        subparsers,
        "occultation",
        "stellar occultation predictions, reports, and chord fits",
        cmd.mutate(
            "create",
            "record a predicted occultation event",
            occultations.create_occultation_event,
            (
                ca.CODE,
                ca.req("--minor-planet", "minor_planet_code"),
                ca.target_arg(),
                ca.req("--predicted-at", "predicted_at"),
                ca.int_arg("--shadow-width-km", required=True, dest="shadow_width_km"),
                *_VELOCITY_ARGS,
                *_PROBABILITY_ARGS,
                ca.NOTES,
            ),
        ),
        cmd.show_command("occultation event", occultations.get_occultation_event),
        cmd.list_command(
            "occultation events",
            occultations.list_occultation_events,
            extra_args=(
                ca.opt("--minor-planet", "minor_planet_code"),
                ca.target_arg(required=False),
            ),
        ),
        cmd.status_command(
            "occultation event", vm.OCCULTATION_STATUSES, occultations.set_occultation_status
        ),
        cmd.mutate(
            "update",
            "correct a prediction while predicted, or notes",
            occultations.update_occultation_event,
            (
                ca.CODE,
                ca.opt("--predicted-at", "predicted_at"),
                ca.int_arg("--shadow-width-km", dest="shadow_width_km"),
                *_VELOCITY_ARGS,
                *_PROBABILITY_ARGS,
                _NOTES_OPT,
            ),
        ),
        cmd.mutate(
            "report",
            "record one station's positive/negative report",
            occultations.record_occultation_report,
            (
                ca.req("--event", "event_code"),
                ca.site_arg(),
                ca.req("--observer"),
                ca.choice("--outcome", vm.REPORT_OUTCOMES, required=True, dest="outcome"),
                ca.int_arg("--cross-track-offset-km", required=True, dest="cross_track_offset_km"),
                ca.text_arg("--station"),
                ca.opt("--disappearance-at", "disappearance_at"),
                ca.opt("--reappearance-at", "reappearance_at"),
                ca.NOTES,
            ),
        ),
        cmd.row_command(
            "report-show",
            "show one occultation report",
            occultations.get_occultation_report,
            (ca.ID,),
            fields={"report_id": "id"},
        ),
        cmd.paged_command(
            "reports",
            "list reports for one occultation event",
            occultations.list_occultation_reports,
            (
                ca.req("--event", "event_code"),
                ca.choice("--outcome", vm.REPORT_OUTCOMES, dest="outcome"),
            ),
        ),
        cmd.mutate(
            "report-update",
            "correct a report's notes",
            occultations.update_occultation_report,
            (ca.ID, _NOTES_OPT),
            fields={"report_id": "id"},
        ),
        cmd.partial_report(
            "chord-fit",
            "circle fit to positive chords (exit 1 if not ok)",
            occultation_chords.chord_fit,
            (ca.CODE,),
            paged=False,
        ),
    )


def register_minor_planets(subparsers: Any) -> None:
    """Register minor-planet and occultation groups."""
    _minor_planet_group(subparsers)
    _occultation_group(subparsers)
