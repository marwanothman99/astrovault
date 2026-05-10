"""Chord fitting: a circle through occultation chord endpoints.

Each positive report is a chord of the minor planet's
silhouette in the shadow plane. Endpoint coordinates are
exact milli-kilometres: along-track from the timing offset
against the predicted instant at the stated shadow velocity
(``(t - predicted_at) x velocity``), cross-track from the
station's stated offset from the predicted centreline. The
fit is the algebraic (Kasa) circle -- least squares on
``x^2 + y^2 = 2a*x + 2b*y + c`` through the shared exact
rational solver -- giving centre (a, b) and radius
``sqrt(c + a^2 + b^2)``. It is a documented approximation:
circular limb, straight shadow motion at constant velocity,
centreline offsets as reported. An elongated body, a
grazing chord, or a wrong centreline offset all bias the
diameter, and the residual RMS beside it is how a reader
judges whether the circle was honest.

Fewer than two positive chords states no circle at all --
the payload says so and exits partial rather than dressing
one chord up as a diameter. A negative report whose
cross-track offset falls inside the fitted circle is
flagged inconsistent: the star should have vanished there,
unless the station's monitored window missed the shadow's
passage, which the report does not state. The flag is a
question for the operator, not a verdict on the report.
"""

from __future__ import annotations

import math

from astrovault import validation_dates as vd
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_minor_planets as vm
from astrovault.errors import state
from astrovault.exact_fit import solve_least_squares
from astrovault.store import Row, Store

MAX_FIT_REPORTS = 1_000
_APPROXIMATION = (
    "algebraic (Kasa) circle fit to chord endpoints in the shadow plane; "
    "circular limb, straight shadow motion at the stated velocity, "
    "cross-track offsets as reported"
)


def _endpoints_milli_km(event: Row, report: Row) -> tuple[tuple[int, int], tuple[int, int]]:
    """Disappearance/reappearance endpoints in shadow-plane milli-km."""
    predicted = vd.parse_datetime(str(event["predicted_at"]), "predicted_at")
    velocity = int(event["shadow_velocity_milli_km_s"])
    cross = int(report["cross_track_offset_km"]) * 1000
    points = []
    for field in ("disappearance_at", "reappearance_at"):
        moment = vd.parse_datetime(str(report[field]), field)
        along = int((moment - predicted).total_seconds()) * velocity
        points.append((along, cross))
    return points[0], points[1]


def chord_fit(store: Store, *, code: str) -> dict[str, object]:
    """Fit a circle to one event's positive chords; partial if it cannot."""
    code = vt.require_code(code)
    event = store.fetch("occultation_events", code, "occultation")
    reports = store.query(
        "SELECT * FROM occultation_reports WHERE event_code = ? ORDER BY id", (code,)
    )
    if len(reports) > MAX_FIT_REPORTS:
        raise state(
            "too_many_reports",
            f"chord fit judges at most {MAX_FIT_REPORTS} reports; " f"{code} has {len(reports)}",
        )
    positives = [row for row in reports if row["outcome"] == "positive"]
    negatives = [row for row in reports if row["outcome"] == "negative"]
    payload: dict[str, object] = {
        "occultation": code,
        "minor_planet": event["minor_planet_code"],
        "target": event["target_code"],
        "status": event["status"],
        "shadow_width_km": event["shadow_width_km"],
        "positive_chords": len(positives),
        "negative_reports": len(negatives),
        "approximation": _APPROXIMATION,
    }
    if len(positives) < vm.MIN_CHORDS_FOR_FIT:
        payload.update(
            {
                "ok": False,
                "reason": "insufficient_chords",
                "detail": f"a circle needs at least {vm.MIN_CHORDS_FOR_FIT} "
                f"positive chords; {code} has {len(positives)}",
            }
        )
        return payload
    endpoints: list[tuple[int, int]] = []
    for report in positives:
        endpoints.extend(_endpoints_milli_km(event, report))
    design = [(2 * x, 2 * y, 1) for x, y in endpoints]
    values = [x * x + y * y for x, y in endpoints]
    solution = solve_least_squares(design, values)
    if solution is None:
        payload.update({"ok": False, "reason": "degenerate_geometry"})
        return payload
    centre_along, centre_cross, constant = solution
    radius_squared = constant + centre_along**2 + centre_cross**2
    if radius_squared <= 0:
        payload.update({"ok": False, "reason": "degenerate_geometry"})
        return payload
    radius_milli = math.sqrt(float(radius_squared))
    residuals = [
        abs(math.hypot(x - float(centre_along), y - float(centre_cross)) - radius_milli)
        for x, y in endpoints
    ]
    rms_milli = math.sqrt(sum(value * value for value in residuals) / len(residuals))
    inconsistent = [
        int(row["id"])
        for row in negatives
        if abs(int(row["cross_track_offset_km"]) * 1000 - float(centre_cross)) < radius_milli
    ]
    diameter_milli = round(2.0 * radius_milli)
    payload.update(
        {
            "ok": not inconsistent,
            "endpoints": len(endpoints),
            "centre_along_track_milli_km": vn.round_half_even_fraction(centre_along),
            "centre_cross_track_milli_km": vn.round_half_even_fraction(centre_cross),
            "radius_milli_km": round(radius_milli),
            "diameter_milli_km": diameter_milli,
            "diameter_km": vn.format_milli(diameter_milli),
            "residual_rms_milli_km": round(rms_milli),
            "inconsistent_negative_report_ids": inconsistent,
        }
    )
    if inconsistent:
        payload["reason"] = "inconsistent_negatives"
    return payload
