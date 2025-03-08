"""Exposure signal-to-noise calculator (pure function).

Documented planning-grade model. A magnitude-0 source delivers
``reference_flux_e_per_s`` electrons per second before losses
(default 10^8, a rough V-band figure for a 2 m class telescope;
callers measuring another band/telescope pass their own). Signal
electrons in an exposure of ``t`` seconds at magnitude ``m`` with
end-to-end throughput ``q`` (basis points) are

    S = F0 * 10^(-0.4 m) * (q / 10000) * t

Noise variance adds source shot noise, sky background
``sky_rate * t * npix``, dark current ``dark_rate * t * npix``, and
read noise ``npix * RN^2`` over the ``npix`` aperture pixels:

    SNR = S / sqrt(S + B + D + npix * RN^2)

Rates enter as exact milli/micro integers; the magnitude factor is
the one transcendental step, so results are reported rounded
half-even to milli-electrons / milli-SNR and are deterministic for
identical inputs. This is an exposure-planning estimate, not a
photometric calibration.
"""

from __future__ import annotations

import math

from astrovault.errors import refuse
from astrovault.validation_numbers import (
    format_milli,
    require_int,
)

DEFAULT_REFERENCE_FLUX_E_PER_S = 100_000_000


def exposure_snr(
    *,
    magnitude_milli: int,
    exposure_milliseconds: int,
    throughput_bps: int = 5000,
    reference_flux_e_per_s: int = DEFAULT_REFERENCE_FLUX_E_PER_S,
    sky_milli_e_per_s_per_pixel: int = 0,
    dark_micro_e_per_s_per_pixel: int = 0,
    read_noise_milli_e: int = 0,
    aperture_pixels: int = 1,
) -> dict[str, object]:
    """SNR and its terms for one exposure; see module docstring."""
    magnitude_milli = require_int(
        magnitude_milli, "magnitude_milli", minimum=-10_000, maximum=40_000
    )
    exposure_milliseconds = require_int(
        exposure_milliseconds, "exposure_milliseconds", minimum=1, maximum=86_400_000
    )
    throughput_bps = require_int(throughput_bps, "throughput_bps", minimum=1, maximum=10_000)
    reference_flux_e_per_s = require_int(
        reference_flux_e_per_s, "reference_flux_e_per_s", minimum=1, maximum=10**15
    )
    sky_milli_e_per_s_per_pixel = require_int(
        sky_milli_e_per_s_per_pixel,
        "sky_milli_e_per_s_per_pixel",
        minimum=0,
        maximum=10**12,
    )
    dark_micro_e_per_s_per_pixel = require_int(
        dark_micro_e_per_s_per_pixel,
        "dark_micro_e_per_s_per_pixel",
        minimum=0,
        maximum=10**12,
    )
    read_noise_milli_e = require_int(
        read_noise_milli_e, "read_noise_milli_e", minimum=0, maximum=1_000_000
    )
    aperture_pixels = require_int(
        aperture_pixels, "aperture_pixels", minimum=1, maximum=1_000_000_000
    )
    seconds = exposure_milliseconds / 1000
    signal = (
        reference_flux_e_per_s
        * 10 ** (-0.4 * magnitude_milli / 1000)
        * (throughput_bps / 10_000)
        * seconds
    )
    sky = sky_milli_e_per_s_per_pixel / 1000 * seconds * aperture_pixels
    dark = dark_micro_e_per_s_per_pixel / 1_000_000 * seconds * aperture_pixels
    read_variance = aperture_pixels * (read_noise_milli_e / 1000) ** 2
    variance = signal + sky + dark + read_variance
    if variance <= 0:  # pragma: no cover - signal is always positive
        raise refuse("snr_undefined", "noise variance is zero")
    snr = signal / math.sqrt(variance)
    return {
        "magnitude": format_milli(magnitude_milli),
        "exposure_seconds": format_milli(exposure_milliseconds),
        "throughput_bps": throughput_bps,
        "reference_flux_e_per_s": reference_flux_e_per_s,
        "aperture_pixels": aperture_pixels,
        "signal_milli_electrons": round(signal * 1000),
        "sky_milli_electrons": round(sky * 1000),
        "dark_milli_electrons": round(dark * 1000),
        "read_noise_variance_milli": round(read_variance * 1000),
        "noise_milli_electrons": round(math.sqrt(variance) * 1000),
        "snr_milli": round(snr * 1000),
        "snr": format_milli(round(snr * 1000)),
        "signal_milli_electrons_per_pixel": round(signal * 1000 / aperture_pixels),
    }
