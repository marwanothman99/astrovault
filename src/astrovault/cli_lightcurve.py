"""CLI declarations for the ``lightcurve`` group.

Declarations only; domain rules live in ``lightcurve``,
``lightcurve_period``, and ``eclipse_events``. Eclipse timing
records are observing-programme actions under ``scheduling``;
statistics, period search, phase folding, classification, and
O-C reports are reads. Classification prints its heuristic note
and reason codes in the payload, always exiting 0 when it
answers -- a suggestion is not a partial answer.

Reads that suggest, writes that record
-------------------------------------
Statistics, period search, phase folding, classification, and
O-C reports are reads: they compute over stored points and
events and change nothing, so they are available to any role
that may look. Eclipse timing records are writes under
``scheduling``, because a timed minimum is an observation the
programme stands behind. Classification always exits 0 when it
answers, even when the answer is ``insufficient-data``: a
suggestion with reason codes is a complete answer, not a
partial one, and making scripts treat "not enough data yet" as
a failure would teach them to ignore the exit code that
matters elsewhere.

Ephemeris arguments
-------------------
The O-C and refinement commands share one ephemeris argument
tuple -- period in either exact spelling, epoch instant, kind
-- declared once so the two commands cannot drift in what an
ephemeris means. Refinement suggests and never applies; there
is no flag to apply it, because adopting a refined ephemeris is
a judgement the operator makes by recording it where ephemerides
live, not a side effect of asking for a suggestion.

Suggestions are labelled suggestions
-----------------------------------
The classification command's help and payload both call the
verdict a suggestion with reason codes, never a classification
of record. Naming is part of correctness here: a triage hint
stored in a notebook as a catalogue type would propagate into
follow-up proposals with authority it never earned.

Eclipse records are observations
--------------------------------
A timed minimum is recorded under scheduling with the other
observing actions, while every computation over those records
is a read. The split mirrors the night: observing is an act,
analysing is a look.

Bounds are echoed
-----------------
Period bounds, bin counts, and series restrictions appear in
analysis payloads, so a result can be repeated from its own
report. A number whose inputs are not in its payload is a
number that cannot be checked later.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import cli_photometry_args as pa
from astrovault import eclipse_events, lightcurve, lightcurve_period
from astrovault import vocab_photometry as vp

_SERIES_ARGS = (
    ca.target_arg(),
    pa.FILTER_REQ,
    ca.instrument_arg(required=False),
    pa.INCLUDE_SUSPECT,
)
_EPHEMERIS_ARGS = (*pa.PERIOD_ARGS, ca.req("--epoch-at", "epoch_at"))
_ECLIPSE_READ_ARGS = (
    ca.target_arg(),
    ca.arg("--kind", choices=vp.ECLIPSE_KINDS, default="primary"),
    *_EPHEMERIS_ARGS,
)


def lightcurve_group(subparsers: Any) -> None:
    """Variability, period, phase, classification, eclipse timing."""
    cg.scheduling_group(
        subparsers,
        "lightcurve",
        "variable-star light curves and eclipse timing",
        cmd.read_command(
            "stats",
            "exact variability statistics (chi-square, amplitude, Stetson-like)",
            lightcurve.variability_stats,
            _SERIES_ARGS,
        ),
        cmd.read_command(
            "period",
            "Lomb-Scargle period search over the light curve",
            lightcurve_period.period_search,
            (
                *_SERIES_ARGS,
                *pa.PERIOD_RANGE_ARGS,
                ca.int_arg("--oversample", default=5),
                ca.int_arg("--top", default=5),
            ),
        ),
        cmd.read_command(
            "phase",
            "exact binned phase fold at one period",
            lightcurve_period.phase_fold,
            (
                *_SERIES_ARGS,
                *pa.PERIOD_ARGS,
                ca.opt("--epoch-at", "epoch_at"),
                ca.int_arg("--bins", default=10),
            ),
        ),
        cmd.read_command(
            "classify",
            "classification suggestion with reason codes (heuristic)",
            lightcurve.classify,
            (
                *_SERIES_ARGS,
                ca.arg("--min-period-days", dest="min_period_days", default="0.05"),
                ca.arg("--max-period-days", dest="max_period_days", default="100"),
            ),
        ),
        cmd.mutate(
            "eclipse-record",
            "record one timed eclipse minimum",
            eclipse_events.record_eclipse,
            (
                ca.target_arg(),
                pa.AT_REQ,
                ca.arg("--kind", choices=vp.ECLIPSE_KINDS, default="primary"),
                ca.int_arg("--uncertainty-seconds", dest="uncertainty_seconds"),
                ca.opt("--depth"),
                ca.int_arg("--depth-milli", dest="depth_milli"),
                ca.instrument_arg(required=False),
                ca.NOTES,
            ),
        ),
        cmd.paged_command(
            "eclipse-list",
            "list timed eclipse minima, oldest first",
            eclipse_events.list_eclipses,
            (
                ca.target_arg(required=False),
                ca.choice("--kind", vp.ECLIPSE_KINDS, dest="kind"),
            ),
        ),
        cmd.read_command(
            "eclipse-oc",
            "O-C residuals against a stated ephemeris",
            eclipse_events.eclipse_oc,
            _ECLIPSE_READ_ARGS,
        ),
        cmd.read_command(
            "eclipse-refine",
            "suggest a refined ephemeris from timed minima (not applied)",
            eclipse_events.eclipse_refine,
            _ECLIPSE_READ_ARGS,
        ),
    )
