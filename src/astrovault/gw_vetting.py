"""Deterministic counterpart vetting score.

The score (0..1000, higher is a stronger counterpart) is computed,
never stored, from four documented integer components so it is
reproducible from the declared inputs alone:

- coincident time (0..300): candidate detection from 60 minutes
  before to 6 hours after the gravitational-wave detection scores
  300; to 24 hours scores 200; to 7 days scores 100; otherwise 0.
  The hour before is admitted because a gamma-ray precursor or a
  clock offset should not zero an otherwise coincident candidate,
  and the checklist flag ``coincident_time`` is true inside the
  -60 minute to 24 hour window.
- host distance (0..300): the host distance difference in basis
  points of the event distance is compared with an allowance of
  the stated tolerance plus the event distance uncertainty, also
  in basis points. Inside half the allowance scores 300, inside
  the allowance 200, inside twice the allowance 100, otherwise 0.
  An unstated host distance scores 0 and reports consistency as
  null -- unmeasured is not inconsistent. The checklist flag
  ``host_distance_consistent`` is the inside-allowance test.
- fading (0..200): at least a magnitude per day scores 200, half
  a magnitude 150, a tenth 100, any positive rate 50, and a
  brightening or unstated rate 0. The checklist flag ``fading``
  is true for a positive rate, false for a stated non-positive
  rate, and null when unmeasured.
- offset (0..200): within 10 arcminutes of the localisation
  scores 200, within 30 scores 150, within 60 scores 100, within
  180 scores 50, otherwise 0.

Example: detected 2 hours after the event (300), host distance
inside half the allowance (300), fading 0.6 magnitudes per day
(150), offset 20 arcminutes (150) scores 900.

Why tiers, not a formula
------------------------
A smooth formula would pretend the inputs carry more precision
than they do: host distances arrive with catalogue scatter, fading
rates from two photometric points, offsets from a localisation
that is itself a probability cloud. Tiers make every point
auditable -- an operator can point at the band a candidate fell
in -- and make the score stable under small corrections that do
not cross a band edge. The bands are wide where the science is
forgiving (a day of coincidence) and narrow where it is not
(the first arcminutes of offset).
Why tiers, not a formula
------------------------
Each component pays out in tiers rather than a continuous
formula because the inputs do not support finer resolution: a
host distance from a catalogue, a fading rate from two epochs,
an offset from a probability cloud. A formula would manufacture
distinctions -- a candidate at 612 against one at 608 -- that
the evidence cannot defend, and operators would chase the
arithmetic instead of the missing observation. Tiers make the
next useful action obvious: a candidate losing distance points
wants a better host redshift, one losing fading points wants a
second epoch, one losing time points wants its detection
instant checked against the alert. The score is a triage
instrument, and its coarseness is the honesty of the design.

"""

from __future__ import annotations

from typing import Any


def _time_points(delta_minutes: int) -> int:
    if -60 <= delta_minutes <= 360:
        return 300
    if 360 < delta_minutes <= 1_440:
        return 200
    if 1_440 < delta_minutes <= 10_080:
        return 100
    return 0


def _distance_points(
    *, distance_mpc_milli: int, uncertainty_mpc_milli: int, host_mpc_milli: int, tolerance_bps: int
) -> tuple[int, int, int, bool]:
    diff_bps = abs(host_mpc_milli - distance_mpc_milli) * 10_000 // distance_mpc_milli
    allowance_bps = tolerance_bps + uncertainty_mpc_milli * 10_000 // distance_mpc_milli
    consistent = diff_bps <= allowance_bps
    if diff_bps * 2 <= allowance_bps:
        points = 300
    elif consistent:
        points = 200
    elif diff_bps <= 2 * allowance_bps:
        points = 100
    else:
        points = 0
    return points, diff_bps, allowance_bps, consistent


def _fading_points(fading_milli_per_day: int | None) -> int:
    if fading_milli_per_day is None or fading_milli_per_day <= 0:
        return 0
    if fading_milli_per_day >= 1_000:
        return 200
    if fading_milli_per_day >= 500:
        return 150
    if fading_milli_per_day >= 100:
        return 100
    return 50


def _offset_points(offset_arcmin_tenths: int) -> int:
    if offset_arcmin_tenths <= 100:
        return 200
    if offset_arcmin_tenths <= 300:
        return 150
    if offset_arcmin_tenths <= 600:
        return 100
    if offset_arcmin_tenths <= 1_800:
        return 50
    return 0


def vetting_components(
    *,
    delta_minutes: int,
    distance_mpc_milli: int,
    uncertainty_mpc_milli: int,
    host_distance_mpc_milli: int | None,
    tolerance_bps: int,
    fading_milli_per_day: int | None,
    offset_arcmin_tenths: int,
) -> dict[str, Any]:
    """The four documented score components and the checklist flags."""
    if host_distance_mpc_milli is None:
        distance_points, diff_bps, allowance_bps, consistent = 0, None, None, None
    else:
        distance_points, diff_bps, allowance_bps, consistent = _distance_points(
            distance_mpc_milli=distance_mpc_milli,
            uncertainty_mpc_milli=uncertainty_mpc_milli,
            host_mpc_milli=host_distance_mpc_milli,
            tolerance_bps=tolerance_bps,
        )
    time_points = _time_points(delta_minutes)
    fading_points = _fading_points(fading_milli_per_day)
    offset_points = _offset_points(offset_arcmin_tenths)
    components: dict[str, Any] = {
        "coincident_time": -60 <= delta_minutes <= 1_440,
        "time_delta_minutes": delta_minutes,
        "time_points": time_points,
        "host_distance_consistent": consistent,
        "host_distance_diff_bps": diff_bps,
        "host_distance_allowance_bps": allowance_bps,
        "distance_points": distance_points,
        "fading": None if fading_milli_per_day is None else fading_milli_per_day > 0,
        "fading_points": fading_points,
        "offset_points": offset_points,
    }
    components["vetting_score"] = time_points + distance_points + fading_points + offset_points
    return components
