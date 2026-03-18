"""Exact phase folding, shared by radial velocities and light curves.

Bin assignment is integer arithmetic on microseconds against an
integer micro-day period, so a point's bin never depends on
float rounding. Bin means are exact (unweighted and
inverse-variance weighted), rounded half-even to the caller's
milli-unit; empty bins report null means, never a fabricated
zero, and counts ride beside means so a singleton bin is never
mistaken for a measurement.

Why integer bin assignment
-------------------------
Phase is a ratio of two integers -- elapsed microseconds over
period microseconds -- and computing it in float invites the
classic boundary bug: a point exactly on a bin edge lands in
different bins on different runs or platforms, and a folded
light curve changes shape for reasons nobody can reproduce.
Integer arithmetic makes bin assignment a pure function of the
stored instants and the stated period, identical everywhere,
forever. The epoch is part of the statement: folding the same
series at the same period from a different epoch is a different
fold, and the payload names the epoch so the difference is
visible rather than mysterious.

Empty bins and counts
---------------------
An empty bin reports null means and a count of zero. It never
reports a mean of zero, which in magnitudes would be a
spectacularly bright fake measurement, and it never borrows
neighbouring bins to fill the gap, because a gap in phase
coverage is information -- usually that the period aliases with
the observing cadence. Counts ride beside means so a singleton
bin is never mistaken for a measurement with the same weight as
a bin of fifty; the weighted mean is offered beside the plain
mean, and where they disagree the uncertainties are telling a
story the operator should hear.

Bins are a presentation, counts are the truth
--------------------------------------------
Binning loses information by construction; the report
therefore carries counts and exact means so the reader can
judge how much. A fold at a wrong period smears structure
across bins, and the counts reveal whether a striking bin is
fifty points or one. The fold never interpolates across empty
phase, because the gap is the observation.

Epoch choice is stated, not defaulted silently
---------------------------------------------
When the operator does not state an epoch, the first point's
instant is used and named in the payload. A fold whose epoch
was chosen invisibly cannot be compared with another fold;
naming the epoch makes two folds comparable or visibly
incomparable, which is the honest pair of outcomes.

Weighted and plain means, both
-----------------------------
The plain mean treats points equally; the weighted mean trusts
the uncertainties. Reporting both lets a reader see whether the
uncertainties are honest: where they disagree beyond noise,
some points' errors are understated, and that is a finding
about the pipeline, not about the star.

Folding is exact, interpretation is not
---------------------------------------
The fold itself is arithmetic with no judgement in it; the
judgement -- is this minimum narrow, is this period real --
lives in the classifier and the operator. Keeping the fold
judgement-free is what lets both of them trust its bins.
"""

from __future__ import annotations

from datetime import datetime
from fractions import Fraction

from astrovault import validation_numbers as vn


def phase_bins(
    moments: list[datetime],
    values: list[int],
    sigmas: list[int],
    *,
    period_micro_days: int,
    epoch: datetime,
    bins: int,
) -> list[dict[str, object]]:
    """Exact binned phase fold: counts beside exact bin means.

    ``values``/``sigmas`` are integer milli-units; means come back
    as ``mean_milli``/``weighted_mean_milli`` for the caller to
    rename into its own unit. Empty bins report null means, never
    a fabricated zero.
    """
    period_us = period_micro_days * 86_400
    grouped: list[list[int]] = [[] for _ in range(bins)]
    for index, moment in enumerate(moments):
        delta = moment - epoch
        delta_us = (delta.days * 86_400 + delta.seconds) * 1_000_000 + delta.microseconds
        grouped[((delta_us % period_us) * bins) // period_us].append(index)
    records: list[dict[str, object]] = []
    for index, members in enumerate(grouped):
        member_values = [values[member] for member in members]
        weighted: int | None = None
        if members:
            numerator = sum((Fraction(values[m], sigmas[m] ** 2) for m in members), Fraction(0))
            denominator = sum((Fraction(1, sigmas[m] ** 2) for m in members), Fraction(0))
            weighted = vn.round_half_even_fraction(numerator / denominator)
        records.append(
            {
                "bin": index,
                "phase_start_milli": index * 1000 // bins,
                "phase_end_milli": (index + 1) * 1000 // bins,
                "count": len(members),
                "mean_milli": (
                    vn.round_half_even_div(sum(member_values), len(member_values))
                    if member_values
                    else None
                ),
                "weighted_mean_milli": weighted,
                "min_milli": min(member_values) if member_values else None,
                "max_milli": max(member_values) if member_values else None,
            }
        )
    return records


def fold_records(
    folded: list[dict[str, object]],
    *,
    mean_key: str,
    weighted_key: str,
    min_key: str,
    max_key: str,
    mean_text_key: str | None = None,
) -> list[dict[str, object]]:
    """Bin rows renamed into the caller's milli-unit words."""
    records: list[dict[str, object]] = []
    for record in folded:
        row: dict[str, object] = {
            "bin": record["bin"],
            "phase_start_milli": record["phase_start_milli"],
            "phase_end_milli": record["phase_end_milli"],
            "count": record["count"],
            mean_key: record["mean_milli"],
        }
        if mean_text_key is not None:
            mean = record["mean_milli"]
            row[mean_text_key] = vn.format_milli(int(str(mean))) if mean is not None else None
        row[weighted_key] = record["weighted_mean_milli"]
        row[min_key] = record["min_milli"]
        row[max_key] = record["max_milli"]
        records.append(row)
    return records


def fold_payload(
    identity: dict[str, object],
    *,
    period_micro_days: int,
    epoch: datetime,
    bins: int,
    count: int,
    records: list[dict[str, object]],
) -> dict[str, object]:
    """The shared phase-fold report shape around caller identity."""
    return {
        **identity,
        "period_micro_days": period_micro_days,
        "period_days": vn.format_micro(period_micro_days),
        "epoch_at": epoch.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "bins": bins,
        "observation_count": count,
        "records": records,
        "total": bins,
    }


def fold_report(
    identity: dict[str, object],
    *,
    moments: list[datetime],
    values: list[int],
    sigmas: list[int],
    period_micro_days: int,
    epoch: datetime,
    bins: int,
    mean_key: str,
    weighted_key: str,
    min_key: str,
    max_key: str,
    mean_text_key: str | None = None,
) -> dict[str, object]:
    """Fold one series and shape the shared report in caller words."""
    folded = phase_bins(
        moments, values, sigmas, period_micro_days=period_micro_days, epoch=epoch, bins=bins
    )
    return fold_payload(
        identity,
        period_micro_days=period_micro_days,
        epoch=epoch,
        bins=bins,
        count=len(values),
        records=fold_records(
            folded,
            mean_key=mean_key,
            weighted_key=weighted_key,
            min_key=min_key,
            max_key=max_key,
            mean_text_key=mean_text_key,
        ),
    )
