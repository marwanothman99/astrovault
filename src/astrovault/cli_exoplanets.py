"""CLI declarations for exoplanet programs: ``candidate``/``transit``/``rv``.

Declarations only; domain rules live in ``exoplanet_candidates``,
``transit_ephemeris``, ``transit_observability``,
``transit_observations``, ``transit_refinement``,
``rv_observations``, ``rv_periodogram``, and
``exoplanet_priority``. Partial answers exit 1 with the full
payload: a prediction or observability page that does not reach
the last cycle in range, and the follow-up priority list while any
candidate lacks an observable window or a depth-SNR estimate.
Candidate registry mutations need ``registry-write``; recording
transit/RV observations is observing work and needs ``scheduling``.

Argument shapes mirror the domain's exact-unit conventions:
decimal-day text for period and epoch (six places at most, so
the micro-day value is exact), integer micro-day overrides for
scripted callers, milli-m/s beside decimal m/s, and declared
vocabularies as argparse choices so a misspelled status fails
before the database opens. Reads need no actor; the priority
report is a read even though it ranks work, because it records
nothing. Partial-answer commands follow the house pattern: the
full payload prints and the exit code is 1, so a cron job can
alert on truncation or an incomplete priority list without
parsing the output. The transit group name is the observable,
not the object: prediction, observability, recording, O-C,
and refinement are all statements about transit windows,
while the candidate group owns the planet record itself.

Help text is part of the contract here: each command's one
line states what it records or refuses, because the operator
reading ``--help`` at 3 a.m. is deciding whether a window is
worth waking a telescope for, and the difference between
predict (arithmetic), observable (geometry), and priority
(policy) is exactly the difference those lines must carry.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import (
    exoplanet_candidates,
    exoplanet_priority,
    rv_observations,
    rv_periodogram,
    transit_ephemeris,
    transit_observability,
    transit_observations,
    transit_refinement,
)
from astrovault import vocab_exoplanets as vx
from astrovault.vocab_registry import EXPOSURE_FILTERS

_CANDIDATE = ca.req("--candidate", "candidate_code")
_CANDIDATE_OPT = ca.opt("--candidate", "candidate_code")
_FROM = ca.req("--from", "from_date")
_TO = ca.req("--to", "to_date")
_MIN_ALTITUDE = ca.arg("--min-altitude-deg", type=float, default=vx.DEFAULT_MIN_ALTITUDE_DEG)
_FILTER = ca.arg("--filter", choices=EXPOSURE_FILTERS, default="V", dest="filter_name")


def _candidate_group(subparsers: Any) -> None:
    """Candidate registry commands plus the priority report.

    Creation takes the ephemeris in decimal-day or micro-day
    spelling; update deliberately has no ephemeris arguments,
    so the CLI cannot express the change the domain forbids.
    Priority is a partial report: it prints the full ranking
    and exits 1 while any candidate lacks a window or an SNR.
    """
    cg.registry_group(
        subparsers,
        "candidate",
        "planet candidates and follow-up prioritisation",
        cmd.mutate(
            "create",
            "create a planet candidate with its initial ephemeris",
            exoplanet_candidates.create_candidate,
            (
                ca.CODE,
                ca.target_arg(),
                ca.NAME,
                ca.opt("--period-days", "period_days"),
                ca.int_arg("--period-micro-days", dest="period_micro_days"),
                ca.int_arg(
                    "--period-uncertainty-micro-days",
                    dest="period_uncertainty_micro_days",
                    default=0,
                ),
                ca.opt("--epoch-days", "epoch_days"),
                ca.int_arg("--epoch-micro-days", dest="epoch_micro_days"),
                ca.int_arg(
                    "--epoch-uncertainty-micro-days",
                    dest="epoch_uncertainty_micro_days",
                    default=0,
                ),
                ca.int_arg("--duration-minutes", dest="duration_minutes", required=True),
                ca.int_arg("--depth-ppm", dest="depth_ppm", required=True),
                ca.arg(
                    "--discovery-method",
                    choices=vx.DISCOVERY_METHODS,
                    default="transit",
                    dest="discovery_method",
                ),
                ca.arg("--status", choices=vx.CANDIDATE_STATUSES, default="candidate"),
                ca.NOTES,
            ),
        ),
        *cg.entity_commands(
            cg.Entity(
                "planet candidate",
                "planet candidates",
                exoplanet_candidates.get_candidate,
                exoplanet_candidates.list_candidates,
                vx.CANDIDATE_STATUSES,
                exoplanet_candidates.set_candidate_status,
                list_extra=(
                    ca.target_arg(required=False),
                    ca.choice("--discovery-method", vx.DISCOVERY_METHODS, dest="discovery_method"),
                ),
            )
        ),
        cmd.code_mutate(
            "update",
            "correct name/duration/depth/method/notes (not the ephemeris)",
            exoplanet_candidates.update_candidate,
            ca.opt("--name"),
            ca.int_arg("--duration-minutes", dest="duration_minutes"),
            ca.int_arg("--depth-ppm", dest="depth_ppm"),
            ca.choice("--discovery-method", vx.DISCOVERY_METHODS, dest="discovery_method"),
            ca.opt("--notes"),
        ),
        cmd.partial_report(
            "priority",
            "rank follow-up by next observable transit and depth SNR",
            exoplanet_priority.followup_priority,
            (
                ca.site_arg(),
                ca.instrument_arg(),
                _FILTER,
                ca.opt("--from", "from_date"),
                ca.int_arg(
                    "--horizon-days",
                    dest="horizon_days",
                    default=vx.DEFAULT_PRIORITY_HORIZON_DAYS,
                ),
                _MIN_ALTITUDE,
                ca.int_arg("--throughput-bps", dest="throughput_bps"),
                ca.arg("--sky-brightness", default=vx.DEFAULT_SKY_BRIGHTNESS),
                ca.arg("--pixel-scale", default=vx.DEFAULT_PIXEL_SCALE),
                ca.int_arg("--aperture-pixels", dest="aperture_pixels", default=25),
            ),
        ),
    )


def _transit_group(subparsers: Any) -> None:
    """Prediction, observability, recording, O-C, and refinement.

    Predict and observable are partial reports when their caps
    truncate; record/refine/apply-refinement are scheduling
    mutations because they are observing-programme actions,
    while prediction itself records nothing and needs no actor.
    """
    cg.scheduling_group(
        subparsers,
        "transit",
        "transit ephemeris, observability, observations, refinement",
        cmd.partial_report(
            "predict",
            "predict transit windows in a date range (exit 1 when truncated)",
            transit_ephemeris.predict_transits,
            (ca.CODE, _FROM, _TO),
        ),
        cmd.partial_report(
            "observable",
            "rank observable transits at a site by coverage (exit 1 when truncated)",
            transit_observability.observable_transits,
            (
                ca.CODE,
                ca.site_arg(),
                _FROM,
                _TO,
                _MIN_ALTITUDE,
                ca.int_arg(
                    "--min-coverage-bps",
                    dest="min_coverage_bps",
                    default=vx.DEFAULT_MIN_COVERAGE_BPS,
                ),
            ),
        ),
        cmd.mutate(
            "record",
            "record an observed transit centre against a cycle",
            transit_observations.record_transit_observation,
            (
                _CANDIDATE,
                ca.int_arg("--cycle", dest="cycle_number", required=True),
                ca.opt("--observed-centre-days", "observed_centre_days"),
                ca.int_arg("--observed-centre-micro-days", dest="observed_centre_micro_days"),
                ca.req("--observer", "observer_code"),
                ca.opt("--run", "run_code"),
                ca.int_arg("--depth-ppm", dest="depth_measured_ppm"),
                ca.arg("--status", choices=vx.TRANSIT_OBSERVATION_STATUSES, default="detected"),
                ca.NOTES,
            ),
        ),
        cmd.row_command(
            "show",
            "show one transit observation",
            transit_observations.get_transit_observation,
            (ca.ID,),
            fields={"observation_id": "id"},
        ),
        cmd.paged_command(
            "list",
            "list transit observations by candidate and cycle",
            transit_observations.list_transit_observations,
            (
                _CANDIDATE_OPT,
                ca.choice("--status", vx.TRANSIT_OBSERVATION_STATUSES),
            ),
        ),
        cmd.report_command(
            "oc",
            "O-C residuals against the current ephemeris, with refinement",
            transit_observations.oc_report,
            (ca.CODE,),
        ),
        cmd.code_read(
            "refine",
            "suggest a least-squares ephemeris from observed centres",
            transit_refinement.refinement_suggestion,
        ),
        cmd.code_mutate(
            "apply-refinement",
            "apply the refinement as a new ephemeris version",
            transit_refinement.apply_refinement,
            ca.NOTES,
        ),
        cmd.paged_command(
            "ephemeris",
            "list ephemeris versions, oldest first",
            transit_refinement.list_ephemeris_versions,
            (ca.CODE,),
        ),
    )


def _rv_group(subparsers: Any) -> None:
    """Velocity recording, periodogram, and phase folding.

    Velocities accept decimal m/s or integer milli-m/s; the
    periodogram bounds accept decimal or micro-day periods,
    matching the candidate spellings so scripts can pass one
    representation through the whole workflow unchanged.
    """
    cg.scheduling_group(
        subparsers,
        "rv",
        "radial-velocity observations, periodogram, phase folding",
        cmd.mutate(
            "record",
            "record a radial velocity from a spectrograph",
            rv_observations.record_rv_observation,
            (
                ca.target_arg(),
                ca.req("--at", "observed_at"),
                ca.opt("--velocity-m-s", "velocity_m_s"),
                ca.int_arg("--velocity-milli-m-s", dest="velocity_milli_m_s"),
                ca.opt("--uncertainty-m-s", "uncertainty_m_s"),
                ca.int_arg("--uncertainty-milli-m-s", dest="uncertainty_milli_m_s"),
                ca.instrument_arg(),
                _CANDIDATE_OPT,
                ca.int_arg("--exposure-id", dest="exposure_id"),
                ca.NOTES,
            ),
        ),
        cmd.row_command(
            "show",
            "show one radial-velocity observation",
            rv_observations.get_rv_observation,
            (ca.ID,),
            fields={"observation_id": "id"},
        ),
        cmd.paged_command(
            "list",
            "list radial velocities in time order",
            rv_observations.list_rv_observations,
            (
                ca.target_arg(required=False),
                _CANDIDATE_OPT,
                ca.instrument_arg(required=False),
            ),
        ),
        cmd.read_command(
            "periodogram",
            "Lomb-Scargle top periods for a target's velocities",
            rv_periodogram.periodogram,
            (
                ca.target_arg(),
                _CANDIDATE_OPT,
                ca.opt("--min-period-days", "min_period_days"),
                ca.int_arg("--min-period-micro-days", dest="min_period_micro_days"),
                ca.opt("--max-period-days", "max_period_days"),
                ca.int_arg("--max-period-micro-days", dest="max_period_micro_days"),
                ca.int_arg("--oversample", default=vx.DEFAULT_OVERSAMPLE),
                ca.int_arg("--top", default=vx.DEFAULT_TOP_PEAKS),
            ),
        ),
        cmd.read_command(
            "phase",
            "phase-fold velocities at a period into exact bins",
            rv_periodogram.phase_fold,
            (
                ca.target_arg(),
                _CANDIDATE_OPT,
                ca.opt("--period-days", "period_days"),
                ca.int_arg("--period-micro-days", dest="period_micro_days"),
                ca.opt("--epoch-at", "epoch_at"),
                ca.int_arg("--bins", default=vx.DEFAULT_PHASE_BINS),
            ),
        ),
    )


def register_exoplanets(subparsers: Any) -> None:
    """Register the three exoplanet command groups.

    Order is candidate, transit, rv: the object, its windows,
    then the velocities, matching the order an operator works
    through a follow-up programme and the order the command
    reference presents them.
    """
    _candidate_group(subparsers)
    _transit_group(subparsers)
    _rv_group(subparsers)
