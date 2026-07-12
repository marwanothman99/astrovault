"""Transit ephemeris: exact integer prediction of transit windows.

A centre is ``epoch + cycle * period`` in integer micro-days, so
cycle -10000 and cycle +10000 are equally exact; there is no float
anywhere in the prediction. Ingress and egress sit half the
declared duration either side of the centre (a box transit; no
ingress shape, limb darkening, or impact parameter is modelled).
Uncertainty padding grows with distance from the epoch: the centre
sigma is ``sqrt(epoch_sigma^2 + (cycle * period_sigma)^2)``,
ceiled to whole micro-days with exact integer square root, and the
padded window extends ingress/egress by that sigma on each side —
the window an observer should actually cover.

Instants: the epoch is a BJD-like Julian day count treated as UTC
(see ``vocab_exoplanets``); one micro-day is exactly 86400
microseconds, so centre/ingress/egress instants are exact to the
microsecond and printed with fractional seconds only when needed.
No barycentric or TDB correction is applied — for a real target
that offset can reach minutes, and the payload says so.

Cycle numbering is anchored at the epoch: cycle 0 is the epoch
transit itself, positive cycles follow it, and negative cycles
precede it, which is how archival photometry from before the
announced epoch is folded in. Range membership is decided by
the centre, not by window overlap, so a transit whose ingress
falls on the last evening of a range but whose centre falls
after midnight belongs to the next range; the padded window in
each record makes that visible rather than surprising. Paging
is over cycles in order and the payload always carries the
full cycle count, so a truncated page is a partial answer with
the arithmetic to request the next page, never a silent cap.
The uncertainty model assumes the epoch and period errors are
independent and Gaussian; real ephemerides often carry a
covariance that makes distant windows better (or worse) than
this quadrature sum, and the padding should be read as a
planning floor. Duration is a box: ingress and egress are
instants, not ramps, and a grazing transit whose flat bottom
is much shorter than its total duration will look shorter than
the window. None of this is hidden in the payload: the time
scale note travels with every prediction.

Worked example, the seeded candidate: epoch 2461465.666667,
period 2.5 days. Cycle 2 centres at 2461470.666667, which is
2027-03-06T04:00:00Z plus 2.88 seconds — the epoch's sixth
decimal is 0.666667 rather than exactly 1/6, and that 2.88
seconds is real in the arithmetic, not rounding noise to be
tidied away. With epoch sigma 500 and period sigma 100
micro-days, cycle 2 padding is ceil(sqrt(500^2 + 200^2)) =
539 micro-days, about 13 minutes: the window an operator
should actually book is the 180-minute transit plus 13
minutes of humility on each side.
"""

from __future__ import annotations

import math
from datetime import date, datetime, timedelta, timezone

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_exoplanets as vx
from astrovault.errors import refuse
from astrovault.exoplanet_candidates import enrich_candidate
from astrovault.registry_list import page_bounds
from astrovault.store import Row, Store
from astrovault.validation_dates import parse_date_window

# Julian date of the Unix epoch, in micro-days.
UNIX_EPOCH_MICRO_DAYS = 2_440_587_500_000
_MICROSECONDS_PER_MICRO_DAY = 86_400


def centre_micro_days(candidate: Row, cycle: int) -> int:
    """Exact predicted centre for ``cycle`` (may be negative)."""
    return int(candidate["epoch_micro_days"]) + cycle * int(candidate["period_micro_days"])


def padding_micro_days(candidate: Row, cycle: int) -> int:
    """One-sigma centre uncertainty at ``cycle``, ceiled to micro-days."""
    epoch_sigma = int(candidate["epoch_uncertainty_micro_days"])
    period_term = cycle * int(candidate["period_uncertainty_micro_days"])
    variance = epoch_sigma * epoch_sigma + period_term * period_term
    root = math.isqrt(variance)
    return root if root * root == variance else root + 1


def micro_days_to_datetime(micro_days: int) -> datetime:
    """UTC instant of a Julian-scale micro-day count, exact."""
    delta = (micro_days - UNIX_EPOCH_MICRO_DAYS) * _MICROSECONDS_PER_MICRO_DAY
    return datetime(1970, 1, 1, tzinfo=timezone.utc) + timedelta(microseconds=delta)


def datetime_to_micro_days(moment: datetime) -> int:
    """Micro-day count of an instant, floored to whole micro-days."""
    delta = moment.astimezone(timezone.utc) - datetime(1970, 1, 1, tzinfo=timezone.utc)
    total_us = (delta.days * 86_400 + delta.seconds) * 1_000_000 + delta.microseconds
    return UNIX_EPOCH_MICRO_DAYS + total_us // _MICROSECONDS_PER_MICRO_DAY


def format_instant(moment: datetime) -> str:
    """ISO UTC text, fractional seconds only when the instant needs them."""
    base = moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    if moment.microsecond:
        fraction = f"{moment.microsecond:06d}".rstrip("0")
        return f"{base}.{fraction}Z"
    return f"{base}Z"


def window_datetimes(candidate: Row, cycle: int) -> tuple[datetime, datetime, datetime]:
    """(ingress, centre, egress) instants for one cycle, unpadded."""
    centre = micro_days_to_datetime(centre_micro_days(candidate, cycle))
    half = timedelta(seconds=int(candidate["duration_minutes"]) * 30)
    return centre - half, centre, centre + half


def window_record(candidate: Row, cycle: int) -> Row:
    """One predicted window as a report row, padding included."""
    ingress, centre, egress = window_datetimes(candidate, cycle)
    padding = padding_micro_days(candidate, cycle)
    pad = timedelta(microseconds=padding * _MICROSECONDS_PER_MICRO_DAY)
    centre_micro = centre_micro_days(candidate, cycle)
    return {
        "cycle": cycle,
        "centre_micro_days": centre_micro,
        "centre_days": vn.format_micro(centre_micro),
        "centre_at": format_instant(centre),
        "ingress_at": format_instant(ingress),
        "egress_at": format_instant(egress),
        "padding_micro_days": padding,
        "padding_milli_minutes": vn.round_half_even_div(padding * 36, 25),
        "padded_ingress_at": format_instant(ingress - pad),
        "padded_egress_at": format_instant(egress + pad),
        "duration_minutes": int(candidate["duration_minutes"]),
        "depth_ppm": int(candidate["depth_ppm"]),
    }


def _ceil_div(numerator: int, denominator: int) -> int:
    """Ceiling division for possibly negative numerators, exact."""
    return -((-numerator) // denominator)


def cycles_between(candidate: Row, start_micro: int, end_micro: int) -> tuple[int, int]:
    """(first, last) cycles whose centres lie in [start, end) micro-days.

    ``last < first`` means no centre falls in the range. Exact
    integer division, so a centre exactly on a bound is decided by
    arithmetic, not float rounding.
    """
    epoch = int(candidate["epoch_micro_days"])
    period = int(candidate["period_micro_days"])
    first = _ceil_div(start_micro - epoch, period)
    last = (end_micro - 1 - epoch) // period
    return first, last


def date_range_micro_days(starts: date, ends: date) -> tuple[int, int]:
    """[start, end) micro-days covering an inclusive UTC date range."""
    start_micro = datetime_to_micro_days(
        datetime(starts.year, starts.month, starts.day, tzinfo=timezone.utc)
    )
    return start_micro, start_micro + ((ends - starts).days + 1) * vx.MICRO_DAYS_PER_DAY


def predict_transits(
    store: Store,
    code: str,
    *,
    from_date: str,
    to_date: str,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, object]:
    """Predicted windows with centres in an inclusive UTC date range.

    A centre belongs to the range when it falls in
    ``[from 00:00 UTC, to+1day 00:00 UTC)``. The answer pages over
    cycles in order and reports ``truncated`` (a partial answer,
    exit 1 at the CLI) when the page does not reach the last cycle.
    """
    candidate = enrich_candidate(
        store.fetch("planet_candidates", vt.require_code(code), "candidate")
    )
    starts, ends = parse_date_window(
        from_date, to_date, start_field="from_date", end_field="to_date"
    )
    if (ends - starts).days + 1 > vx.MAX_PREDICT_RANGE_DAYS:
        raise refuse(
            "range_too_large",
            f"prediction range may span at most {vx.MAX_PREDICT_RANGE_DAYS} days",
        )
    limit, offset = page_bounds(limit, offset)
    start_micro, end_micro = date_range_micro_days(starts, ends)
    first, last = cycles_between(candidate, start_micro, end_micro)
    total = max(0, last - first + 1)
    page_first = first + offset
    page_last = min(last, page_first + limit - 1)
    records = (
        [window_record(candidate, cycle) for cycle in range(page_first, page_last + 1)]
        if page_first <= page_last
        else []
    )
    truncated = offset + len(records) < total
    return {
        "ok": not truncated,
        "candidate_code": candidate["code"],
        "target_code": candidate["target_code"],
        "status": candidate["status"],
        "period_days": candidate["period_days"],
        "epoch_days": candidate["epoch_days"],
        "from_date": starts.isoformat(),
        "to_date": ends.isoformat(),
        "time_scale": "BJD-like day count treated as UTC; no barycentric/TDB correction",
        "records": records,
        "total": total,
        "truncated": truncated,
    }
