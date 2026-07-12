"""Transit observations, O-C residuals, and ephemeris refinement.

Each observation records an observed centre (exact micro-days)
against a cycle number; the stored offset is that centre minus the
prediction under the ephemeris current at record time, in
milli-minutes rounded half-even from the exact rational
(``diff_micro_days * 36 / 25``). The O-C report recomputes offsets
against the *current* ephemeris, so after a refinement the same
observations show their residuals under the new line while the
stored offsets preserve what was believed when they were taken.

Refinement is an unweighted least-squares line of observed centre
against cycle over detected/partial observations, computed with
exact :class:`~fractions.Fraction` arithmetic: the suggested period
and epoch are the exact slope/intercept rounded half-even to whole
micro-days. No outlier rejection is performed — a bad centre pulls
the line, and the reported RMS is how the operator sees it.
Applying a refinement (``transit_refinement``) appends a new
ephemeris version; old versions are never rewritten.

An observation is a claim about one cycle, and the record-time
checks protect that claim: the centre must lie within half a
period of the prediction for its cycle (otherwise the cycle
number is almost certainly wrong, and the error says to check
it), the observer must be a registered investigator, and a
linked run must exist. The same observer reporting the same
centre for the same cycle twice is a conflict, while a second
observer, or a re-reduction with a different centre, is a
second row — the refinement then weights both, which is why
the O-C report lists every row rather than averaging silently.
Non-detections and inconclusive attempts are first-class rows
with the predicted centre recorded as observed-centre
placeholder only insofar as the caller states one; they carry
no centre into the fit, but they are the evidence that a
window was covered, which is what makes a later false-positive
verdict defensible. Depth measured is optional because many
follow-up windows constrain timing without a trustworthy
depth, and forcing a number would manufacture precision.

Depth measured beside the centre is what separates a timing
programme from a confirmation programme: a centre at the
predicted time with the predicted depth is a detection, a
centre with half the depth is a blend or a grazing geometry
asking for imaging, and a window covered to depth with no
centre is the false-positive evidence. Recording all three
outcomes in one table, with one status vocabulary, is what
lets the O-C report and the priority ranking read the same
history the operator remembers. Observer attribution is
required for the same reason audit attribution is: a centre
nobody will sign is a centre nobody should fit.
"""

from __future__ import annotations

import fractions
import math

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_exoplanets as vx
from astrovault.errors import AstrovaultError, conflict, state
from astrovault.exoplanet_candidates import enrich_candidate
from astrovault.registry_list import paged_table
from astrovault.registry_write import fetch_by_id, insert_audited_row
from astrovault.store import Row, Store
from astrovault.transit_ephemeris import centre_micro_days
from astrovault.transit_refinement import centre_points, fit_ephemeris


def offset_milli_minutes(diff_micro_days: int) -> int:
    """Micro-day difference as milli-minutes, exact round-half-even."""
    return vn.round_half_even_div(diff_micro_days * 36, 25)


def _enrich_observation(row: Row, candidate: Row) -> Row:
    """Attach decimal text, prediction, and current-ephemeris O-C."""
    predicted = centre_micro_days(candidate, int(row["cycle_number"]))
    row["observed_centre_days"] = vn.format_micro(int(row["observed_centre_micro_days"]))
    row["predicted_centre_micro_days"] = predicted
    row["centre_offset_minutes"] = vn.format_milli(int(row["centre_offset_milli_minutes"]))
    row["oc_milli_minutes"] = offset_milli_minutes(
        int(row["observed_centre_micro_days"]) - predicted
    )
    return row


def record_transit_observation(
    store: Store,
    *,
    actor: str,
    candidate_code: str,
    cycle_number: int,
    observed_centre_days: str | int | None = None,
    observed_centre_micro_days: int | None = None,
    observer_code: str,
    run_code: str | None = None,
    depth_measured_ppm: int | None = None,
    status: str = "detected",
    notes: str = "",
) -> Row:
    """Record one observed centre against its cycle, audited.

    The centre must lie within half a period of the cycle
    prediction, the observer and any linked run must exist,
    and an identical centre from the same observer for the
    same cycle is a conflict rather than a second data point.
    """
    actor = vt.require_actor(actor)
    candidate_code = vt.require_code(candidate_code, "candidate_code")
    observer_code = vt.require_code(observer_code, "observer_code")
    run_code = vt.optional_code(run_code, "run_code")
    cycle = vn.require_int(
        cycle_number, "cycle_number", minimum=-vx.MAX_CYCLE_NUMBER, maximum=vx.MAX_CYCLE_NUMBER
    )
    observed = vn.parse_exact_bounded(
        observed_centre_days,
        observed_centre_micro_days,
        vn.parse_decimal_micro,
        "observed_centre_days",
        minimum=vx.MIN_EPOCH_MICRO_DAYS,
        maximum=vx.MAX_EPOCH_MICRO_DAYS,
    )
    values: dict[str, object] = {
        "candidate_code": candidate_code,
        "run_code": run_code,
        "cycle_number": cycle,
        "observed_centre_micro_days": observed,
        "depth_measured_ppm": vn.optional_int(
            depth_measured_ppm, "depth_measured_ppm", minimum=0, maximum=vx.MAX_DEPTH_PPM
        ),
        "status": vt.require_choice(status, vx.TRANSIT_OBSERVATION_STATUSES, "status"),
        "observer_code": observer_code,
        "notes": vt.optional_text(notes, "notes"),
    }
    with store.transaction():
        candidate = store.fetch("planet_candidates", candidate_code, "candidate")
        store.fetch("investigators", observer_code, "investigator")
        if run_code is not None:
            store.fetch("observing_runs", run_code, "run")
        diff = observed - centre_micro_days(candidate, cycle)
        if abs(diff) * 2 > int(candidate["period_micro_days"]):
            raise state(
                "centre_outside_cycle",
                f"observed centre is more than half a period from the cycle {cycle} "
                "prediction; check the cycle number",
            )
        duplicate = store.query_one(
            "SELECT id FROM transit_observations WHERE candidate_code = ? "
            "AND cycle_number = ? AND observer_code = ? "
            "AND observed_centre_micro_days = ?",
            (candidate_code, cycle, observer_code, observed),
        )
        if duplicate is not None:
            raise conflict(
                "transit_observation_exists",
                f"candidate {candidate_code} cycle {cycle} already has this "
                f"centre from {observer_code} (id {duplicate['id']})",
            )
        values["centre_offset_milli_minutes"] = offset_milli_minutes(diff)
        row = insert_audited_row(
            store,
            "transit_observations",
            values,
            actor,
            "transit-observation.record",
            candidate=candidate_code,
            cycle=cycle,
            status=values["status"],
            observer=observer_code,
        )
        return _enrich_observation(row, candidate)


def get_transit_observation(store: Store, observation_id: int) -> Row:
    """One transit observation with its O-C against the current line.

    The stored offset (against the ephemeris at record time)
    and the recomputed residual (against today's ephemeris)
    are both present; their difference is exactly what later
    refinements changed, which is the point of keeping both.
    """
    row = fetch_by_id(
        store,
        "transit_observations",
        vn.require_id(observation_id, "id"),
        "transit_observation",
    )
    candidate = store.fetch("planet_candidates", str(row["candidate_code"]), "candidate")
    return _enrich_observation(row, candidate)


def list_transit_observations(
    store: Store,
    *,
    candidate_code: str | None = None,
    status: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    """Paged observations by candidate/cycle, optionally one status.

    Cycle order is the natural reading order for timing work,
    so listing sorts by cycle rather than by record time; a
    late-reported archival centre slots into its cycle place.
    """
    candidate_code = vt.optional_code(candidate_code, "candidate_code")
    if candidate_code is not None:
        store.fetch("planet_candidates", candidate_code, "candidate")
    rows, total = paged_table(
        store,
        "transit_observations",
        equals={
            "candidate_code": candidate_code,
            "status": vt.optional_choice(status, vx.TRANSIT_OBSERVATION_STATUSES, "status"),
        },
        order_by="candidate_code, cycle_number, id",
        page=(limit, offset),
    )
    candidates: dict[str, Row] = {}
    for row in rows:
        code = str(row["candidate_code"])
        if code not in candidates:
            candidates[code] = store.fetch("planet_candidates", code, "candidate")
        _enrich_observation(row, candidates[code])
    return rows, total


def oc_report(store: Store, code: str, *, limit: int = 100, offset: int = 0) -> dict[str, object]:
    """O-C residuals against the current ephemeris, with refinement."""
    candidate = enrich_candidate(
        store.fetch("planet_candidates", vt.require_code(code), "candidate")
    )
    rows, total = list_transit_observations(
        store, candidate_code=str(candidate["code"]), limit=limit, offset=offset
    )
    points = centre_points(store, str(candidate["code"]))
    diffs = [centre - centre_micro_days(candidate, cycle) for cycle, centre in points]
    trend_milli: int | None = None
    if len({cycle for cycle, _centre in points}) >= 2:
        count = len(points)
        sum_x = sum(cycle for cycle, _centre in points)
        sum_d = sum(diffs)
        sum_xx = sum(cycle * cycle for cycle, _centre in points)
        sum_xd = sum(cycle * diff for (cycle, _centre), diff in zip(points, diffs, strict=True))
        slope = fractions.Fraction(count * sum_xd - sum_x * sum_d, count * sum_xx - sum_x * sum_x)
        trend_milli = vn.round_half_even_div(slope.numerator * 36, slope.denominator * 25)
    summary: dict[str, object] = {
        "centre_bearing_count": len(points),
        "trend_milli_minutes_per_cycle": trend_milli,
        "mean_oc_milli_minutes": (
            vn.round_half_even_div(sum(diffs) * 36, 25 * len(diffs)) if diffs else None
        ),
        "rms_oc_milli_minutes": (
            round(math.sqrt(sum(d * d for d in diffs) / len(diffs)) * 36 / 25) if diffs else None
        ),
        "max_abs_oc_milli_minutes": (
            max(abs(offset_milli_minutes(d)) for d in diffs) if diffs else None
        ),
    }
    try:
        suggestion: dict[str, object] | None = fit_ephemeris(points)
        unavailable = None
    except AstrovaultError as error:  # a typed refusal becomes a reason, not a failure
        suggestion = None
        unavailable = error.code
    return {
        "candidate_code": candidate["code"],
        "target_code": candidate["target_code"],
        "period_days": candidate["period_days"],
        "epoch_days": candidate["epoch_days"],
        "summary": summary,
        "refinement": suggestion,
        "refinement_unavailable": unavailable,
        "records": rows,
        "total": total,
    }
