"""Radiometer sensitivity and spectral-line arithmetic.

The radiometer equation states the thermal noise of a total
power measurement: ``rms = SEFD / sqrt(n_pol * bandwidth *
integration)``, with bandwidth in hertz and integration in
seconds. SEFD -- the system equivalent flux density, the flux
density that doubles the system temperature -- enters in exact
milli-janskys, bandwidth in milli-megahertz (kilohertz, so
hertz are a thousand times the stored integer), and integration
in whole minutes. The answer rounds to micro-janskys. The
inverse question -- how long to integrate for a target rms --
is exact rational arithmetic before its final ceiling to
milli-seconds: a required integration that rounded down would
promise noise the telescope will not reach, so it always
rounds up, and the milli-minute spelling ceilings again from
the exact value rather than from the rounded seconds.

Spectral lines use the radio velocity convention
``v = c (nu_rest - nu_obs) / nu_rest`` with the exact defined
speed of light, stated beside the optical-convention redshift
``z = nu_rest / nu_obs - 1`` so the two are never confused:
at small shifts they agree, at large ones the payload shows
both and names each. Velocity resolution from a channel width
is ``c * channel / nu_obs``. Frequencies are milli-megahertz
throughout, so redshift and velocity are exact rationals
rounding half-even to micro-units and milli-km/s at the
boundary. These are kinematic statements about stated
frequencies; no barycentric or LSR correction is applied,
because the correction belongs to the observatory's ephemeris,
not to a frequency subtraction.

What the calculator does not claim
---------------------------------
The radiometer equation is thermal noise only. It knows
nothing about confusion, calibration transfer, flagging
losses, or the difference between the stated SEFD and the
system temperature on a humid afternoon, and the payload
names the formula so nobody mistakes the output for a
guaranteed image noise. Required integration ceilings at
every spelling for the same reason: a plan built on a
rounded-down integration is a plan to miss the target rms.
Spectral-line velocity is likewise a convention, stated in
the payload, not a measurement of the source: the radio
convention compresses large redshifts toward c, the optical
redshift does not, and showing both keeps a catalogue
cross-match from comparing unlike quantities. Channel
resolution divides by the observed frequency because the
channel is fixed in the receiver, not in the source frame.
"""

from __future__ import annotations

import math
from fractions import Fraction

from astrovault import validation_numbers as vn
from astrovault import vocab_radio as vr
from astrovault.errors import refuse
from astrovault.exact_quantities import milli_quantity, optional_milli_quantity, reject_unknown_fields
from astrovault.radio_baselines import SPEED_OF_LIGHT_M_S
from astrovault.store import Store

# Speed of light in milli-km/s is the same integer as m/s.
_C_MILLI_KM_S = SPEED_OF_LIGHT_M_S


def rms_micro_jy(
    *, sefd_milli_jy: int, bandwidth_milli_mhz: int, integration_minutes: int, polarisations: int
) -> int:
    """Thermal rms noise in micro-janskys, radiometer equation.

    ``SEFD / sqrt(n_pol * bandwidth_hz * integration_s)`` with
    the SEFD converted from milli-janskys to micro-janskys
    before the division, rounding to the nearest micro-jansky.
    """
    samples = polarisations * bandwidth_milli_mhz * 1000 * integration_minutes * 60
    return round(sefd_milli_jy * 1000 / math.sqrt(samples))


def required_integration_milli_seconds(
    *, sefd_milli_jy: int, bandwidth_milli_mhz: int, polarisations: int, target_rms_micro_jy: int
) -> int:
    """Integration for a target rms, exact rational, ceiling milli-seconds.

    Inverting the radiometer equation:
    ``t = (SEFD / rms)^2 / (n_pol * bandwidth_hz)`` where the
    SEFD-to-rms ratio in matching units is
    ``sefd_milli_jy * 1000 / target_rms_micro_jy``.
    """
    ratio = Fraction(sefd_milli_jy * 1000, target_rms_micro_jy)
    seconds = ratio * ratio / (polarisations * bandwidth_milli_mhz * 1000)
    milli_seconds = seconds * 1000
    return -(-milli_seconds.numerator // milli_seconds.denominator)


def _polarisations(value: int) -> int:
    """One or two polarisations; anything else is a malformed statement."""
    if value not in vr.POLARISATIONS:
        raise refuse("invalid_choice", f"polarisations must be 1 or 2: {value}")
    return value


SENSITIVITY_FIELDS = (
    "sefd_jy",
    "sefd_milli_jy",
    "bandwidth_mhz",
    "bandwidth_milli_mhz",
    "target_rms_micro_jy",
)


def sensitivity_report(
    store: Store | None = None,
    *,
    integration_minutes: int | None = None,
    polarisations: int = 2,
    **quantities: object,
) -> dict[str, object]:
    """Sensitivity calculator: rms, and required time for a target.

    Integration minutes may be omitted when only the required
    integration for a stated target rms is wanted; one of the
    two questions must be asked.
    """
    reject_unknown_fields(quantities, SENSITIVITY_FIELDS)
    sefd = milli_quantity(
        quantities,
        "sefd_jy",
        "sefd_milli_jy",
        bounds=(vr.MIN_SEFD_MILLI_JY, vr.MAX_SEFD_MILLI_JY),
    )
    bandwidth = milli_quantity(
        quantities,
        "bandwidth_mhz",
        "bandwidth_milli_mhz",
        bounds=(vr.MIN_BANDWIDTH_MILLI_MHZ, vr.MAX_BANDWIDTH_MILLI_MHZ),
    )
    target = quantities.get("target_rms_micro_jy")
    if target is not None:
        target = vn.require_int(
            target,  # type: ignore[arg-type]
            "target_rms_micro_jy",
            minimum=vr.MIN_TARGET_RMS_MICRO_JY,
            maximum=vr.MAX_TARGET_RMS_MICRO_JY,
        )
    if integration_minutes is None and target is None:
        raise refuse(
            "blank_field",
            "give integration_minutes, a target_rms_micro_jy, or both",
        )
    payload: dict[str, object] = {
        "sefd_milli_jy": sefd,
        "sefd_jy": vn.format_milli(sefd),
        "bandwidth_milli_mhz": bandwidth,
        "bandwidth_mhz": vn.format_milli(bandwidth),
        "polarisations": _polarisations(polarisations),
        "formula": "rms = SEFD / sqrt(n_pol * bandwidth_hz * integration_s)",
    }
    if integration_minutes is not None:
        minutes = vn.require_int(
            integration_minutes,
            "integration_minutes",
            minimum=vr.MIN_INTEGRATION_MINUTES,
            maximum=vr.MAX_INTEGRATION_MINUTES,
        )
        rms = rms_micro_jy(
            sefd_milli_jy=sefd,
            bandwidth_milli_mhz=bandwidth,
            integration_minutes=minutes,
            polarisations=polarisations,
        )
        payload["integration_minutes"] = minutes
        payload["rms_micro_jy"] = rms
        payload["rms_milli_jy"] = vn.format_milli(round(rms / 1000))
    if target is not None:
        milli_seconds = required_integration_milli_seconds(
            sefd_milli_jy=sefd,
            bandwidth_milli_mhz=bandwidth,
            polarisations=polarisations,
            target_rms_micro_jy=target,
        )
        payload["target_rms_micro_jy"] = target
        payload["required_integration_milli_seconds"] = milli_seconds
        payload["required_integration_seconds"] = vn.format_milli(milli_seconds)
        milli_minutes = -(-milli_seconds // 60_000) * 1000
        payload["required_integration_milli_minutes"] = milli_minutes
        payload["required_integration_minutes"] = vn.format_milli(milli_minutes)
    return payload


LINE_FIELDS = (
    "rest_frequency_mhz",
    "rest_frequency_milli_mhz",
    "observed_frequency_mhz",
    "observed_frequency_milli_mhz",
    "channel_width_mhz",
    "channel_width_milli_mhz",
)


def line_report(store: Store | None = None, **quantities: object) -> dict[str, object]:
    """Redshift and radio-convention velocity of a spectral line.

    Rest and observed frequencies in milli-megahertz; the
    optional channel width adds the velocity resolution
    ``c * channel / observed``.
    """
    reject_unknown_fields(quantities, LINE_FIELDS)
    rest = milli_quantity(
        quantities,
        "rest_frequency_mhz",
        "rest_frequency_milli_mhz",
        bounds=(vr.MIN_FREQUENCY_MILLI_MHZ, vr.MAX_FREQUENCY_MILLI_MHZ),
    )
    observed = milli_quantity(
        quantities,
        "observed_frequency_mhz",
        "observed_frequency_milli_mhz",
        bounds=(vr.MIN_FREQUENCY_MILLI_MHZ, vr.MAX_FREQUENCY_MILLI_MHZ),
    )
    channel = optional_milli_quantity(
        quantities,
        "channel_width_mhz",
        "channel_width_milli_mhz",
        bounds=(vr.MIN_CHANNEL_MILLI_MHZ, vr.MAX_CHANNEL_MILLI_MHZ),
    )
    redshift_micro = vn.round_half_even_fraction(Fraction((rest - observed) * 1_000_000, observed))
    velocity_milli = vn.round_half_even_fraction(Fraction(_C_MILLI_KM_S * (rest - observed), rest))
    payload: dict[str, object] = {
        "rest_frequency_milli_mhz": rest,
        "rest_frequency_mhz": vn.format_milli(rest),
        "observed_frequency_milli_mhz": observed,
        "observed_frequency_mhz": vn.format_milli(observed),
        "redshift_micro": redshift_micro,
        "redshift": vn.format_micro(redshift_micro),
        "velocity_milli_km_s": velocity_milli,
        "velocity_km_s": vn.format_milli(velocity_milli),
        "velocity_convention": "radio: v = c (nu_rest - nu_obs) / nu_rest; z = nu_rest/nu_obs - 1",
    }
    if channel is not None:
        resolution = vn.round_half_even_fraction(Fraction(_C_MILLI_KM_S * channel, observed))
        payload["channel_width_milli_mhz"] = channel
        payload["channel_width_mhz"] = vn.format_milli(channel)
        payload["velocity_resolution_milli_km_s"] = resolution
        payload["velocity_resolution_km_s"] = vn.format_milli(resolution)
    return payload
