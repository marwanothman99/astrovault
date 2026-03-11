"""Lomb-Scargle periodogram and phase folding for RV series.

The search and fold are the shared ``periodogram`` and
``phase_folding`` modules (also used by photometric light
curves); this module states only what is radial-velocity
specific: the series source, the declared caps in
``vocab_exoplanets``, and the milli-m/s payload words. Phase of
maximum is relative to the first velocity in the series. A
period quoted to the micro-day from the peak grid is a grid
location, not a measurement uncertainty, and the semi-amplitude
assumes a sinusoid, so an eccentric orbit's excursion is larger.

Velocities and magnitudes share the search, not the words
---------------------------------------------------------
This wrapper states only what is radial-velocity specific: the
series source, the observation-count bounds, and the
milli-metres-per-second payload words. The grid, caps, peak
shape, and false-alarm approximation are the shared search
report's, identical to the light-curve surface, so an operator
who learns one period report can read the other and a fix to
the approximation lands in both at once. The count ceiling is
refused with its arithmetic rather than truncated, for the same
reason as everywhere else: a period found in a silently chosen
prefix of the velocities is a different claim from a period in
the series.

Phase of maximum is relative to the first velocity in the
series, stated in the payload, because an absolute phase would
require an epoch convention the data do not carry. The
semi-amplitude assumes a sinusoid and therefore understates an
eccentric orbit's excursion; the method note says so where the
number is reported.

Candidate restriction
---------------------
A velocity series may be restricted to one candidate, and the
restriction is echoed in the identity fields. Mixing candidates
would blend two hypotheses into one periodogram; the explicit
restriction keeps each hypothesis's evidence separate and
comparable.

Too many velocities is a refusal, not a sample
----------------------------------------------
Beyond the declared ceiling the search refuses with the count
shown. Sampling the series down silently would change the
window function and the aliases, and the resulting period
would describe the sample, not the star.

Baseline is reported
-------------------
The time baseline of the series rides in the report, because a
period longer than the baseline is an extrapolation wearing a
peak's clothing. The reader can see the relationship without
recomputing it from the observations.
"""





from __future__ import annotations

from datetime import datetime

from astrovault import vocab_exoplanets as vx
from astrovault.errors import state
from astrovault.periodogram_report import SEARCH_CAPS, period_bound, run_search
from astrovault.phase_folding import fold_report
from astrovault.rv_observations import rv_series
from astrovault.store import Row, Store
from astrovault.validation_dates import parse_datetime
from astrovault.validation_numbers import require_int


def _arrays(rows: list[Row]) -> tuple[list[datetime], list[float], list[float]]:
    moments = [parse_datetime(str(row["observed_at"]), "observed_at") for row in rows]
    values = [float(row["velocity_milli_m_s"]) for row in rows]
    sigmas = [float(row["uncertainty_milli_m_s"]) for row in rows]
    return moments, values, sigmas


def periodogram(
    store: Store,
    *,
    target_code: str,
    candidate_code: str | None = None,
    min_period_days: str | int | None = None,
    min_period_micro_days: int | None = None,
    max_period_days: str | int | None = None,
    max_period_micro_days: int | None = None,
    oversample: int = vx.DEFAULT_OVERSAMPLE,
    top: int = vx.DEFAULT_TOP_PEAKS,
) -> dict[str, object]:
    """Top Lomb-Scargle peaks for a target's RV series."""
    rows = rv_series(store, target_code, candidate_code)
    count = len(rows)
    if count < vx.MIN_PERIODOGRAM_OBSERVATIONS:
        raise state(
            "insufficient_observations",
            f"periodogram needs at least {vx.MIN_PERIODOGRAM_OBSERVATIONS} "
            f"velocities; target {target_code} has {count}",
        )
    if count > vx.MAX_PERIODOGRAM_OBSERVATIONS:
        raise state(
            "too_many_observations",
            f"periodogram judges at most {vx.MAX_PERIODOGRAM_OBSERVATIONS} "
            f"velocities; target {target_code} has {count}",
        )
    moments, values, sigmas = _arrays(rows)
    bound_values = [min_period_days, min_period_micro_days]
    bound_values += [max_period_days, max_period_micro_days, oversample, top]
    return run_search(
        {"target_code": target_code, "candidate_code": candidate_code},
        moments=moments,
        values=values,
        sigmas=sigmas,
        bounds=tuple(bound_values),  # type: ignore[arg-type]
        caps=SEARCH_CAPS,
        noun="velocities",
        amplitude_milli_key="semi_amplitude_milli_m_s",
        amplitude_key="semi_amplitude_m_s",
        baseline_message="all velocities share one instant; no period is measurable",
    )


def phase_fold(
    store: Store,
    *,
    target_code: str,
    candidate_code: str | None = None,
    period_days: str | int | None = None,
    period_micro_days: int | None = None,
    epoch_at: str | None = None,
    bins: int = vx.DEFAULT_PHASE_BINS,
) -> dict[str, object]:
    """Exact binned phase fold of a target's RV series at one period."""
    rows = rv_series(store, target_code, candidate_code)
    if not rows:
        raise state("insufficient_observations", f"target {target_code} has no radial velocities")
    period = period_bound(period_days, period_micro_days, "period_days")
    bins = require_int(bins, "bins", minimum=vx.MIN_PHASE_BINS, maximum=vx.MAX_PHASE_BINS)
    moments, _values, _sigmas = _arrays(rows)
    epoch = parse_datetime(epoch_at, "epoch_at") if epoch_at else moments[0]
    return fold_report(
        {"target_code": target_code, "candidate_code": candidate_code},
        moments=moments,
        values=[int(row["velocity_milli_m_s"]) for row in rows],
        sigmas=[int(row["uncertainty_milli_m_s"]) for row in rows],
        period_micro_days=period,
        epoch=epoch,
        bins=bins,
        mean_key="mean_milli_m_s",
        weighted_key="weighted_mean_milli_m_s",
        min_key="min_milli_m_s",
        max_key="max_milli_m_s",
    )
