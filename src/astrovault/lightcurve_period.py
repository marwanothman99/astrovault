"""Period search and phase folding for photometric light curves.

The search and fold are the shared ``periodogram`` and
``phase_folding`` modules radial velocities use; this module
states only what is photometry-specific: the series source
(``good`` points in one filter, ``suspect`` only on request),
the declared grid caps shared with the RV search, and
milli-magnitude payload words. Brighter is smaller, so a phase
of maximum is the faintest phase of the fitted sinusoid; the
payload says so rather than flipping signs to hide it.

Series selection is the analysis contract
----------------------------------------
Every light-curve surface reads the same series: ``good``
points in one filter, ``suspect`` only when the operator asks,
``rejected`` never, optionally restricted to one instrument.
That single selection rule, stated in ``series_points`` and
used here and by the statistics module, is what makes a period
search and a variability verdict comparable -- they judged the
same rows. An analysis that quietly included suspect points
would find periods the statistics module cannot see, and the
disagreement would look like astrophysics instead of a bug.

Magnitude sign honesty
----------------------
Brighter is smaller, and the payload says so where the phase of
maximum is reported, because a reader arriving from flux or
velocity work will otherwise invert the light curve in their
head. The code never flips magnitudes into a pseudo-flux to
make maxima look like maxima; the convention is stated, the
numbers are stored as measured, and the note travels with the
report into whatever script consumes it.

Bounds are the operator's hypothesis
-----------------------------------
The period range searched is stated by the operator and echoed
in the report, because a period search over all periods finds
aliases and cadence artefacts alongside real signals. Narrowing
the range is scientific judgement; the system's job is to make
the searched range visible in the answer so the judgement can
be reviewed, not to search everything and rank the artefacts
first.

Instrument restriction is explicit
---------------------------------
Folding or searching one instrument's points is an explicit
restriction the payload echoes, because different instruments
have different zero-points and a mixed series can manufacture
a period at the cadence of instrument swaps. The default mixes
only when the operator has not restricted, and the identity
fields say which choice was made.

Suspect points are opt-in, echoed
---------------------------------
Including suspect points changes the series and therefore the
answer, so the choice is a flag whose effect the payload's
count makes visible. Two searches differing only in that flag
are comparable precisely because everything else -- grid,
caps, shape -- is shared.

The search echoes its bounds
---------------------------
Minimum and maximum period, oversample, and the count judged
are in every report, so a peak can be evaluated against the
hypothesis space that produced it. A period found at the edge
of the searched range is visibly at the edge.
"""






from __future__ import annotations

from datetime import datetime

from astrovault import vocab_exoplanets as vx
from astrovault import vocab_photometry as vp
from astrovault.errors import state
from astrovault.periodogram_report import SEARCH_CAPS, period_bound, run_search
from astrovault.phase_folding import fold_report
from astrovault.photometry_points import series_points
from astrovault.store import Row, Store
from astrovault.validation_dates import parse_datetime
from astrovault.validation_numbers import require_int


def _identity(target_code: str, filter_name: str, instrument_code: str | None) -> dict[str, object]:
    return {
        "target_code": target_code,
        "filter_name": filter_name,
        "instrument_code": instrument_code,
    }


def series_arrays(rows: list[Row]) -> tuple[list[datetime], list[float], list[float]]:
    """Moments, magnitudes, and sigmas for one stored series."""
    moments = [parse_datetime(str(row["observed_at"]), "observed_at") for row in rows]
    values = [float(row["magnitude_milli"]) for row in rows]
    sigmas = [float(row["uncertainty_milli"]) for row in rows]
    return moments, values, sigmas


def series_rows(
    store: Store,
    target_code: str,
    filter_name: str,
    instrument_code: str | None,
    include_suspect: bool,
) -> list[Row]:
    return series_points(
        store,
        target_code,
        filter_name,
        instrument_code=instrument_code,
        include_suspect=include_suspect,
    )


def period_search(
    store: Store,
    *,
    target_code: str,
    filter_name: str,
    min_period_days: str | int | None = None,
    min_period_micro_days: int | None = None,
    oversample: int = vx.DEFAULT_OVERSAMPLE,
    top: int = vx.DEFAULT_TOP_PEAKS,
    max_period_days: str | int | None = None,
    max_period_micro_days: int | None = None,
    instrument_code: str | None = None,
    include_suspect: bool = False,
) -> dict[str, object]:
    """Top Lomb-Scargle peaks for a target's light curve in one filter."""
    rows = series_rows(store, target_code, filter_name, instrument_code, include_suspect)
    count = len(rows)
    if count < vp.MIN_PERIOD_SEARCH_POINTS:
        raise state(
            "insufficient_observations",
            f"period search needs at least {vp.MIN_PERIOD_SEARCH_POINTS} "
            f"points; target {target_code} has {count} in filter {filter_name}",
        )
    moments, values, sigmas = series_arrays(rows)
    bounds = (
        min_period_days,
        min_period_micro_days,
        max_period_days,
        max_period_micro_days,
        oversample,
        top,
    )
    return run_search(
        _identity(target_code, filter_name, instrument_code),
        moments=moments,
        values=values,
        sigmas=sigmas,
        bounds=bounds,
        caps=SEARCH_CAPS,
        noun="points",
        amplitude_milli_key="semi_amplitude_milli",
        amplitude_key="semi_amplitude",
        baseline_message="all points share one instant; no period is measurable",
        extra={"magnitude_note": "brighter is smaller; phase of maximum is the faintest phase"},
    )


def phase_fold(
    store: Store,
    *,
    target_code: str,
    filter_name: str,
    period_days: str | int | None = None,
    period_micro_days: int | None = None,
    epoch_at: str | None = None,
    bins: int = vx.DEFAULT_PHASE_BINS,
    instrument_code: str | None = None,
    include_suspect: bool = False,
) -> dict[str, object]:
    """Exact binned phase fold of a light curve at one period."""
    rows = series_rows(store, target_code, filter_name, instrument_code, include_suspect)
    if not rows:
        raise state(
            "insufficient_observations",
            f"target {target_code} has no {filter_name} photometry points",
        )
    period = period_bound(period_days, period_micro_days, "period_days")
    bins = require_int(bins, "bins", minimum=vx.MIN_PHASE_BINS, maximum=vx.MAX_PHASE_BINS)
    moments, _values, _sigmas = series_arrays(rows)
    epoch = parse_datetime(epoch_at, "epoch_at") if epoch_at else moments[0]
    return fold_report(
        _identity(target_code, filter_name, instrument_code),
        moments=moments,
        values=[int(row["magnitude_milli"]) for row in rows],
        sigmas=[int(row["uncertainty_milli"]) for row in rows],
        period_micro_days=period,
        epoch=epoch,
        bins=bins,
        mean_key="mean_milli",
        weighted_key="weighted_mean_milli",
        min_key="min_milli",
        max_key="max_milli",
        mean_text_key="mean",
    )
