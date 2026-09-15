"""Modified Julian Date conversions for microlensing instants.

Stored epochs are integer micro-days of MJD (epoch
1858-11-17T00:00Z); datetimes convert at the reporting
boundary, rounded to the nearest second or micro-day as the
surface states. One declaration of the epoch, so t0, packet
promotion, and observation instants cannot drift apart.
One clock for the model
----------------------
Microlensing parameters live on the MJD axis because that is
the axis surveys publish on; converting through one module
keeps the epoch definition -- MJD zero at 1858-11-17T00:00Z --
stated once, beside the rounding rule for instants that fall
between micro-days. Every report carries the model note so a
predicted magnitude is never quoted without the approximation
that produced it.
Rounding an instant to the nearest micro-day is stated, not
hidden, because t0 comparisons in the refit search happen in
stored units and a silent truncation would bias every stated
peak earlier by up to half a quantum. The conversion back to
datetime text is exact-second, matching the precision every
other timestamp in the system carries.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from astrovault import validation_dates as vd
from astrovault import validation_numbers as vn
from astrovault import vocab_microlensing as vm
from astrovault.errors import refuse

MJD_EPOCH = datetime(1858, 11, 17, tzinfo=timezone.utc)
MODEL_NOTE = "point-lens point-source model; no finite-source, parallax, or binary-lens terms"


def mjd_to_datetime_text(mjd: float) -> str:
    """One MJD instant as UTC text, rounded to the nearest second."""
    return vd.format_datetime(MJD_EPOCH + timedelta(seconds=round(mjd * 86_400)))


def datetime_to_mjd(moment: datetime) -> float:
    """One UTC instant as Modified Julian Date."""
    return (moment - MJD_EPOCH).total_seconds() / 86_400


def resolve_instant(at: str | None, mjd: str | int | None) -> float:
    """One instant as MJD from a datetime or MJD decimal spelling."""
    if (at is None) == (mjd is None):
        raise refuse("ambiguous_quantity", "give exactly one of at or mjd")
    if at is not None:
        return datetime_to_mjd(vd.parse_datetime(at, "at"))
    micro_day = vn.parse_exact_bounded(
        mjd,
        None,
        vn.parse_decimal_micro,
        "mjd",
        minimum=vm.MIN_T0_MICRO_DAY,
        maximum=vm.MAX_T0_MICRO_DAY,
    )
    return micro_day / 1_000_000
