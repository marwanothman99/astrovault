"""Ephemeris refinement: exact least squares over observed centres.

The fit is an unweighted line of observed centre against cycle
over detected/partial transit observations, computed with exact
:class:`~fractions.Fraction` arithmetic: the suggested period and
epoch are the exact slope/intercept rounded half-even to whole
micro-days, and the one-sigma uncertainties come from the residual
scatter when degrees of freedom allow. No outlier rejection is
performed — a bad centre pulls the line, and the reported RMS is
how the operator sees it. Applying a refinement appends a new
ephemeris version and moves the candidate's current values in the
same audited transaction; old versions are never rewritten, so a
prediction made under an old ephemeris stays reproducible.

The fit is deliberately the simplest defensible one: unweighted
least squares of centre against cycle. Weighting by per-centre
uncertainties would be better statistics, but Astrovault does not
store centre uncertainties, and inventing weights from depth or
status would be false sophistication. Exact rational arithmetic
matters at the margins: with cycles in the thousands and
centres in trillions of micro-days, float64 normal equations
lose the micro-day digits the suggestion is rounded to, while
``Fraction`` keeps every digit and the rounding is a stated
half-even rule. Two points fit exactly and report zero
uncertainty flagged as an exact fit — a warning, not a boast,
since two centres cannot distinguish period error from timing
noise. With more points the uncertainties come from the
residual scatter in the standard way, capped at the declared
bounds so an applied version always satisfies the same
validation as a created candidate. Applying when the suggestion
reproduces the current ephemeris is refused as unchanged, so
the version history contains only real changes. The RMS is
stored on the version: a refinement whose RMS later looks
anomalous can be traced to the centres that produced it.

When to apply is an operator judgement the tool informs but
does not make: the suggestion, its RMS, and the O-C trend
together say whether the line moved because the ephemeris was
wrong or because one centre was. A refinement applied after
every new centre would chase noise and inflate the version
history; one applied never leaves predictions drifting until
windows miss. The stored RMS per version makes the history
auditable either way — a version whose RMS jumped is visible
years later, with the observation count that produced it.
Uncertainties from residual scatter assume the centres are
independent measurements of one linear ephemeris; transit
timing variations, if present, inflate the scatter and the
uncertainties together, which is the conservative direction.
"""

from __future__ import annotations

import math
from fractions import Fraction

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_exoplanets as vx
from astrovault.errors import state
from astrovault.exoplanet_candidates import enrich_candidate
from astrovault.registry_common import insert_row, paged_table, update_row
from astrovault.store import Row, Store


def _suggested_int(suggestion: dict[str, object], field: str) -> int:
    """One integer field of a fit suggestion, contract-checked."""
    value = suggestion[field]
    assert isinstance(value, int)  # noqa: S101 - fit contract
    return value


def centre_points(store: Store, candidate_code: str) -> list[tuple[int, int]]:
    """Detected/partial (cycle, centre) points in cycle order.

    Not-detected and inconclusive rows are excluded: they are
    evidence a window was covered, not measurements of where
    its centre was, and including them would pull the line
    toward predictions nobody observed.
    """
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
    suggestion = fit_ephemeris(centre_points(store, str(candidate["code"])))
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
        suggestion = fit_ephemeris(centre_points(store, code))
        current = (
            int(candidate["period_micro_days"]),
            int(candidate["period_uncertainty_micro_days"]),
            int(candidate["epoch_micro_days"]),
            int(candidate["epoch_uncertainty_micro_days"]),
        )
        proposed = tuple(
            _suggested_int(suggestion, field)
            for field in (
                "period_micro_days",
                "period_uncertainty_micro_days",
                "epoch_micro_days",
                "epoch_uncertainty_micro_days",
            )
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
        insert_row(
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
        update_row(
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
    """Ephemeris history oldest first, with decimal-day text.

    Oldest first because the history is a story: announcement,
    then each refinement with its RMS and observation count,
    so a reader can see the ephemeris converge — or wander.
    """
    code = vt.require_code(code)
    store.fetch("planet_candidates", code, "candidate")
    rows, total = paged_table(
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
