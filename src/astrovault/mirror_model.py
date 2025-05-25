"""Reflectivity degradation model: pure date arithmetic, no store.

Each coating type loses a declared number of basis points per
calendar month since coating (``vocab_optics``), pro-rated by the
exact fraction of the current monthly interval elapsed and floored
to whole basis points, so a prediction never overstates the damage
and identical inputs always give identical integers. The recoat due
date is found by binary search over the prediction itself, so the
date and the forecast cannot disagree.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from fractions import Fraction

from astrovault import validation_numbers as vn
from astrovault import vocab_optics as vo
from astrovault.errors import refuse


def _add_months(day: date, months: int) -> date:
    """``day`` plus calendar months, clamping the day of month."""
    total = day.year * 12 + (day.month - 1) + months
    year, month = divmod(total, 12)
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def elapsed_months(coated_on: date, on: date) -> Fraction:
    """Exact calendar months from ``coated_on`` to ``on`` as a Fraction.

    Whole months land on the (clamped) monthly anniversary; the
    remainder is the exact fraction of the current monthly interval,
    so 15 Jan to 30 Jul is 6 + 15/31 months, never a 30-day fiction.
    """
    if on < coated_on:
        raise refuse(
            "date_before_coating",
            f"{on.isoformat()} is before the coating date {coated_on.isoformat()}",
        )
    whole = (on.year - coated_on.year) * 12 + (on.month - coated_on.month)
    while _add_months(coated_on, whole) > on:
        whole -= 1
    while _add_months(coated_on, whole + 1) <= on:
        whole += 1
    start = _add_months(coated_on, whole)
    interval = (_add_months(coated_on, whole + 1) - start).days
    return Fraction(whole) + Fraction((on - start).days, interval)


def degradation_bps(coating: str, coated_on: date, on: date) -> int:
    """Modelled reflectivity loss in basis points by ``on`` (floored)."""
    rate = vo.COATING_DEGRADATION_BPS_PER_MONTH[coating]
    loss = rate * elapsed_months(coated_on, on)
    return loss.numerator // loss.denominator


def predicted_reflectivity_bps(
    reflectivity_bps: int, coating: str, coated_on: date, on: date
) -> int:
    """Fresh reflectivity minus modelled degradation, floored at zero."""
    return max(0, reflectivity_bps - degradation_bps(coating, coated_on, on))


def recoat_due_on(reflectivity_bps: int, coating: str, coated_on: date, threshold_bps: int) -> date:
    """First date the predicted reflectivity falls below the threshold.

    Exact by binary search over the prediction itself, so the date and
    the forecast can never disagree about the arithmetic.
    """
    if reflectivity_bps < threshold_bps:
        return coated_on
    rate = vo.COATING_DEGRADATION_BPS_PER_MONTH[coating]
    months_needed = -(-(reflectivity_bps - threshold_bps + 1) // rate)
    low, high = coated_on, _add_months(coated_on, months_needed)
    while (high - low).days > 1:
        middle = low + timedelta(days=(high - low).days // 2)
        if predicted_reflectivity_bps(reflectivity_bps, coating, coated_on, middle) < threshold_bps:
            high = middle
        else:
            low = middle
    return high


def require_threshold_bps(value: int) -> int:
    return vn.require_int(value, "threshold_bps", minimum=1, maximum=10_000)


def require_reflectivity_within_cap(coating: str, reflectivity_bps: int, field: str) -> int:
    """A measured reflectivity may not exceed its coating's fresh cap."""
    cap = vo.COATING_FRESH_CAP_BPS[coating]
    if reflectivity_bps > cap:
        raise refuse(
            "reflectivity_above_fresh_cap",
            f"{field} {reflectivity_bps} bps exceeds the fresh {coating} " f"cap of {cap} bps",
        )
    return reflectivity_bps
