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
Applying a refinement appends a new ephemeris version and moves
the candidate's current values in the same audited transaction;
old versions are never rewritten.
"""

from __future__ import annotations

import math
from fractions import Fraction

from astrovault import registry_common as rc
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_exoplanets as vx
from astrovault.errors import AstrovaultError, conflict, state
from astrovault.exoplanet_candidates import enrich_candidate
from astrovault.store import Row, Store
from astrovault.transit_ephemeris import centre_micro_days


def offset_milli_minutes(diff_micro_days: int) -> int:
    """Micro-day difference as milli-minutes, exact round-half-even."""
    return vn.round_half_even_div(diff_micro_days * 36, 25)


def _enrich_observation(row: Row, candidate: Row) -> Row:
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
        row = rc.insert_audited_row(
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
    row = rc.fetch_by_id(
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
    candidate_code = vt.optional_code(candidate_code, "candidate_code")
    if candidate_code is not None:
        store.fetch("planet_candidates", candidate_code, "candidate")
    rows, total = rc.paged_table(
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


def _centre_points(store: Store, candidate_code: str) -> list[tuple[int, int]]:
    rows = store.query(
        "SELECT cycle_number, observed_centre_micro_days FROM transit_observations "
        "WHERE candidate_code = ? AND status IN ('detected', 'partial') "
        "ORDER BY cycle_number, id",
        (candidate_code,),
    )
    return [(int(r["cycle_number"]), int(r["observed_centre_micro_days"])) for r in rows]


def fit_ephemeris(points: list[tuple[int, int]]) -> dict[str, object]:
    """Exact least-squares line centre = epoch + cycle * period.

    ``points`` are (cycle, centre micro-days). Returns the suggested
    ephemeris rounded half-even to micro-days, residual RMS in
    milli-minutes, and one-sigma uncertainties estimated from the
    residuals when degrees of freedom allow (two points fit exactly
    and report zero uncertainty, flagged ``exact_fit``).
    """
    distinct = {cycle for cycle, _centre in points}
    if len(points) < 2 or len(distinct) < 2:
        raise state(
            "insufficient_observations",
            "ephemeris refinement needs detected/partial centres at " "two or more distinct cycles",
        )
    count = len(points)
    sum_x = sum(cycle for cycle, _ in points)
    sum_y = sum(centre for _, centre in points)
    sum_xx = sum(cycle * cycle for cycle, _ in points)
    sum_xy = sum(cycle * centre for cycle, centre in points)
    denominator = count * sum_xx - sum_x * sum_x
    slope = Fraction(count * sum_xy - sum_x * sum_y, denominator)
    intercept = (Fraction(sum_y) - slope * sum_x) / count
    period = vn.round_half_even_div(slope.numerator, slope.denominator)
    epoch = vn.round_half_even_div(intercept.numerator, intercept.denominator)
    if not vx.MIN_PERIOD_MICRO_DAYS <= period <= vx.MAX_PERIOD_MICRO_DAYS:
        raise state(
            "refinement_out_of_bounds",
            f"refined period {vn.format_micro(period)} days is outside the declared bounds",
        )
    if not vx.MIN_EPOCH_MICRO_DAYS <= epoch <= vx.MAX_EPOCH_MICRO_DAYS:
        raise state(
            "refinement_out_of_bounds",
            f"refined epoch {vn.format_micro(epoch)} is outside the declared bounds",
        )
    residuals = [Fraction(centre) - (intercept + slope * cycle) for cycle, centre in points]
    ssr = sum((residual * residual for residual in residuals), Fraction(0))
    rms_micro = math.sqrt(float(ssr) / count)
    period_uncertainty = 0
    epoch_uncertainty = 0
    if count > 2:
        sigma = math.sqrt(float(ssr) / (count - 2))
        sxx = float(Fraction(denominator, count))
        period_uncertainty = math.ceil(sigma / math.sqrt(sxx))
        epoch_uncertainty = math.ceil(sigma * math.sqrt(1.0 / count + (sum_x / count) ** 2 / sxx))
    return {
        "observation_count": count,
        "cycle_span": max(distinct) - min(distinct),
        "period_micro_days": period,
        "period_days": vn.format_micro(period),
        "period_uncertainty_micro_days": min(period_uncertainty, period // 2),
        "epoch_micro_days": epoch,
        "epoch_days": vn.format_micro(epoch),
        "epoch_uncertainty_micro_days": min(epoch_uncertainty, vx.MAX_EPOCH_UNCERTAINTY_MICRO_DAYS),
        "rms_milli_minutes": round(rms_micro * 36 / 25),
        "exact_fit": count == 2,
    }


def refinement_suggestion(store: Store, code: str) -> dict[str, object]:
    """The least-squares ephemeris beside the current one, unapplied."""
    candidate = enrich_candidate(
        store.fetch("planet_candidates", vt.require_code(code), "candidate")
    )
    suggestion = fit_ephemeris(_centre_points(store, str(candidate["code"])))
    return {
        "candidate_code": candidate["code"],
        "current_period_micro_days": candidate["period_micro_days"],
        "current_period_days": candidate["period_days"],
        "current_epoch_micro_days": candidate["epoch_micro_days"],
        "current_epoch_days": candidate["epoch_days"],
        "suggested": suggestion,
        "method": "unweighted least squares over detected/partial centres, exact Fraction",
    }


def apply_refinement(store: Store, *, actor: str, code: str, notes: str = "") -> Row:
    """Apply the refinement: new ephemeris version, audited, atomic."""
    actor, code = vt.require_actor_code(actor, code)
    notes = vt.optional_text(notes, "notes")
    with store.transaction():
        candidate = store.fetch("planet_candidates", code, "candidate")
        suggestion = fit_ephemeris(_centre_points(store, code))
        current = (
            int(candidate["period_micro_days"]),
            int(candidate["period_uncertainty_micro_days"]),
            int(candidate["epoch_micro_days"]),
            int(candidate["epoch_uncertainty_micro_days"]),
        )
        proposed = (
            int(suggestion["period_micro_days"]),  # type: ignore[arg-type]
            int(suggestion["period_uncertainty_micro_days"]),  # type: ignore[arg-type]
            int(suggestion["epoch_micro_days"]),  # type: ignore[arg-type]
            int(suggestion["epoch_uncertainty_micro_days"]),  # type: ignore[arg-type]
        )
        if proposed == current:
            raise state(
                "ephemeris_unchanged",
                f"refinement of {code} reproduces the current ephemeris; nothing to apply",
            )
        latest = store.query_one(
            "SELECT COALESCE(MAX(version), 0) AS v FROM ephemeris_versions "
            "WHERE candidate_code = ?",
            (code,),
        )
        version = int(latest["v"]) + 1 if latest else 1
        rc.insert_row(
            store,
            "ephemeris_versions",
            {
                "candidate_code": code,
                "version": version,
                "period_micro_days": proposed[0],
                "period_uncertainty_micro_days": proposed[1],
                "epoch_micro_days": proposed[2],
                "epoch_uncertainty_micro_days": proposed[3],
                "source": "refinement",
                "observation_count": suggestion["observation_count"],
                "rms_milli_minutes": suggestion["rms_milli_minutes"],
                "applied_by": actor,
                "notes": notes,
            },
            stamp_updated=False,
        )
        rc.update_row(
            store,
            "planet_candidates",
            code,
            {
                "period_micro_days": proposed[0],
                "period_uncertainty_micro_days": proposed[1],
                "epoch_micro_days": proposed[2],
                "epoch_uncertainty_micro_days": proposed[3],
            },
        )
        store.audit_action(
            actor,
            "candidate.apply-refinement",
            code,
            version=version,
            period_micro_days=proposed[0],
            epoch_micro_days=proposed[2],
            observation_count=suggestion["observation_count"],
            rms_milli_minutes=suggestion["rms_milli_minutes"],
        )
        row = enrich_candidate(store.fetch("planet_candidates", code, "candidate"))
        row["ephemeris_version"] = version
        row["refinement"] = suggestion
        return row


def list_ephemeris_versions(
    store: Store, code: str, *, limit: int = 100, offset: int = 0
) -> tuple[list[Row], int]:
    code = vt.require_code(code)
    store.fetch("planet_candidates", code, "candidate")
    rows, total = rc.paged_table(
        store,
        "ephemeris_versions",
        equals={"candidate_code": code},
        order_by="version",
        page=(limit, offset),
    )
    for row in rows:
        row["period_days"] = vn.format_micro(int(row["period_micro_days"]))
        row["epoch_days"] = vn.format_micro(int(row["epoch_micro_days"]))
    return rows, total


def oc_report(store: Store, code: str, *, limit: int = 100, offset: int = 0) -> dict[str, object]:
    """O-C residuals against the current ephemeris, with refinement."""
    candidate = enrich_candidate(
        store.fetch("planet_candidates", vt.require_code(code), "candidate")
    )
    rows, total = list_transit_observations(
        store, candidate_code=str(candidate["code"]), limit=limit, offset=offset
    )
    points = _centre_points(store, str(candidate["code"]))
    diffs = [centre - centre_micro_days(candidate, cycle) for cycle, centre in points]
    summary: dict[str, object] = {
        "centre_bearing_count": len(points),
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
