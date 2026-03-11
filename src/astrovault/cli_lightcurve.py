"""CLI declarations for the ``lightcurve`` group.

Declarations only; domain rules live in ``lightcurve``,
``lightcurve_period``, and ``eclipse_events``. Eclipse timing
records are observing-programme actions under ``scheduling``;
statistics, period search, phase folding, classification, and
O-C reports are reads. Classification prints its heuristic note
and reason codes in the payload, always exiting 0 when it
answers -- a suggestion is not a partial answer.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_common as cc
from astrovault import cli_photometry_args as pa
from astrovault import eclipse_events, lightcurve, lightcurve_period
from astrovault import vocab_photometry as vp

_SERIES_ARGS = (
    cc.target_arg(),
    pa.FILTER_REQ,
    cc.instrument_arg(required=False),
    pa.INCLUDE_SUSPECT,
)
_EPHEMERIS_ARGS = (*pa.PERIOD_ARGS, cc.req("--epoch-at", "epoch_at"))


def lightcurve_group(subparsers: Any) -> None:
    """Variability, period, phase, classification, eclipse timing."""
    cc.scheduling_group(
        subparsers,
        "lightcurve",
        "variable-star light curves and eclipse timing",
        cc.read_command(
            "stats",
            "exact variability statistics (chi-square, amplitude, Stetson-like)",
            lightcurve.variability_stats,
            _SERIES_ARGS,
        ),
        cc.read_command(
            "period",
            "Lomb-Scargle period search over the light curve",
            lightcurve_period.period_search,
            (
                *_SERIES_ARGS,
                *pa.PERIOD_RANGE_ARGS,
                cc.int_arg("--oversample", default=5),
                cc.int_arg("--top", default=5),
            ),
        ),
        cc.read_command(
            "phase",
            "exact binned phase fold at one period",
            lightcurve_period.phase_fold,
            (
                *_SERIES_ARGS,
                *pa.PERIOD_ARGS,
                cc.opt("--epoch-at", "epoch_at"),
                cc.int_arg("--bins", default=10),
            ),
        ),
        cc.read_command(
            "classify",
            "classification suggestion with reason codes (heuristic)",
            lightcurve.classify,
            (
                *_SERIES_ARGS,
                cc.arg("--min-period-days", dest="min_period_days", default="0.05"),
                cc.arg("--max-period-days", dest="max_period_days", default="100"),
            ),
        ),
        cc.mutate(
            "eclipse-record",
            "record one timed eclipse minimum",
            eclipse_events.record_eclipse,
            (
                cc.target_arg(),
                pa.AT_REQ,
                cc.arg("--kind", choices=vp.ECLIPSE_KINDS, default="primary"),
                cc.int_arg("--uncertainty-seconds", dest="uncertainty_seconds"),
                cc.opt("--depth"),
                cc.int_arg("--depth-milli", dest="depth_milli"),
                cc.instrument_arg(required=False),
                cc.NOTES,
            ),
        ),
        cc.paged_command(
            "eclipse-list",
            "list timed eclipse minima, oldest first",
            eclipse_events.list_eclipses,
            (
                cc.target_arg(required=False),
                cc.choice("--kind", vp.ECLIPSE_KINDS, dest="kind"),
            ),
        ),
        cc.read_command(
            "eclipse-oc",
            "O-C residuals against a stated ephemeris",
            eclipse_events.eclipse_oc,
            (
                cc.target_arg(),
                cc.arg("--kind", choices=vp.ECLIPSE_KINDS, default="primary"),
                *_EPHEMERIS_ARGS,
            ),
        ),
        cc.read_command(
            "eclipse-refine",
            "suggest a refined ephemeris from timed minima (not applied)",
            eclipse_events.eclipse_refine,
            (
                cc.target_arg(),
                cc.arg("--kind", choices=vp.ECLIPSE_KINDS, default="primary"),
                *_EPHEMERIS_ARGS,
            ),
        ),
    )
