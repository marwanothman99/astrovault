"""Microlensing prediction and threshold-crossing reports.

Instants arrive as UTC datetimes or MJD decimal text and are
judged in MJD float at the reporting boundary; stored
parameters stay exact integers. A false-alarm event still
predicts -- the numbers are how the false alarm was judged --
but its payload is not ``ok``, so the CLI exits partial.
Threshold reports state why a crossing never happens (always
brighter than the threshold, or never that bright) instead of
returning an empty pair a script might read as zero duration.
Reports, not state
------------------
Prediction and threshold reports derive everything from the
stated parameters at read time and store nothing, so a
corrected fit is reflected immediately and there is no cached
peak to disagree with the row. A false-alarm event still
predicts -- the arithmetic is the arithmetic -- but the report
says not-ok, because acting on a condemned event's peak is an
operator decision that should look deliberate. Threshold
crossings state why a threshold is never crossed instead of
returning an empty list that could mean either answer.
The instant may be stated as a datetime or as an MJD, but not
both: two spellings of one instant that disagree by rounding
would make the report depend on which the reader believed.
Peak and baseline figures ride along with every prediction so
the predicted magnitude can be read against the event's own
range without a second command.
Threshold reports answer the scheduling question directly:
when does the event become bright enough to be worth the
telescope, and when does it stop being so. Stating both
crossings with their instants lets an operator book the
window rather than poll the prediction, and the degenerate
case where the threshold equals the peak is reported as the
single instant it is instead of an empty interval.
"""

from __future__ import annotations

from astrovault import validation_numbers as vn
from astrovault.microlensing_events import get_event, params_of
from astrovault.microlensing_model import (
    magnification,
    predicted_magnitude_milli,
    separation_u,
    threshold_crossings,
)
from astrovault.microlensing_time import MODEL_NOTE, mjd_to_datetime_text, resolve_instant
from astrovault.photometry_common import parse_magnitude
from astrovault.store import Store


def predict_event(
    store: Store, code: str, *, at: str | None = None, mjd: str | int | None = None
) -> dict[str, object]:
    """Predicted magnification and magnitude at one instant."""
    row = get_event(store, code)
    params = params_of(row)
    instant = resolve_instant(at, mjd)
    magnitude_milli = predicted_magnitude_milli(params, instant)
    return {
        "ok": row["status"] != "false-alarm",
        "event_code": row["code"],
        "status": row["status"],
        "at": mjd_to_datetime_text(instant),
        "mjd": vn.format_micro(round(instant * 1_000_000)),
        "days_from_peak_milli": round((instant - params.t0_mjd) * 1000),
        "u_micro": round(separation_u(params, instant) * 1_000_000),
        "magnification_milli": round(magnification(separation_u(params, instant)) * 1000),
        "predicted_magnitude_milli": magnitude_milli,
        "predicted_magnitude": vn.format_milli(magnitude_milli),
        "peak_at": row["t0_at"],
        "peak_magnitude_milli": row["peak_magnitude_milli"],
        "baseline_magnitude_milli": row["baseline_magnitude_milli"],
        "model": MODEL_NOTE,
    }


def threshold_report(
    store: Store,
    code: str,
    *,
    threshold_magnitude: str | int | None = None,
    threshold_magnitude_milli: int | None = None,
) -> dict[str, object]:
    """When the light curve crosses a magnitude threshold, or why never."""
    row = get_event(store, code)
    params = params_of(row)
    threshold = parse_magnitude(
        threshold_magnitude, threshold_magnitude_milli, "threshold_magnitude"
    )
    crossings = threshold_crossings(params, threshold)
    payload: dict[str, object] = {
        "event_code": row["code"],
        "status": row["status"],
        "threshold_magnitude_milli": threshold,
        "threshold_magnitude": vn.format_milli(threshold),
        "peak_magnitude_milli": row["peak_magnitude_milli"],
        "baseline_magnitude_milli": row["baseline_magnitude_milli"],
        "model": MODEL_NOTE,
    }
    if isinstance(crossings, str):
        payload.update(ok=False, reason=crossings, rising_at=None, falling_at=None)
        return payload
    rising, falling = crossings
    payload.update(
        ok=True,
        reason=None,
        rising_at=mjd_to_datetime_text(rising),
        falling_at=mjd_to_datetime_text(falling),
        rising_mjd=vn.format_micro(round(rising * 1_000_000)),
        falling_mjd=vn.format_micro(round(falling * 1_000_000)),
        duration_milli_days=round((falling - rising) * 1000),
    )
    return payload
