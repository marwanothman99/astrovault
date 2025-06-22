"""Exposure-time calculator: required seconds for a target SNR.

The documented planning model extends ``detector_snr``: a magnitude-0
source delivers ``reference_flux_e_per_s`` electrons per second before
losses, so at magnitude ``m`` (plus extinction ``kX`` when an airmass
is declared) with end-to-end throughput ``q`` basis points the signal
rate is ``s = F0 * 10^(-0.4 m) * q/10000``. Sky brightness ``mu``
mag/arcsec^2 over pixels of scale ``p`` arcsec gives a sky rate per
pixel ``F0 * 10^(-0.4 mu) * p^2 * q/10000``, quantised to whole
milli-electrons per second so the detector SNR function reproduces
the calculator's arithmetic exactly. With background variance rate
``b`` (sky plus dark over the aperture) and read variance
``npix * RN^2``,

    SNR(t) = s t / sqrt((s + b) t + npix RN^2)

which inverts in closed form (the positive quadratic root). The
answer is the ceiling to whole seconds, verified against
``exposure_snr`` at that exposure and one second less. A target that
needs more than the declared maximum exposure, or that would saturate
the detector's full well in a single exposure before reaching the
target, is refused as unreachable rather than answered with a number
nobody can take.

Two refusals are kept distinct because they ask for different
remedies. ``snr_unreachable`` means the target needs more than the
declared maximum exposure: split the observation, bin, or accept a
lower signal-to-noise ratio. ``snr_unreachable_saturation`` means
the source fills the detector's full well before the target is
reached in one exposure: shorten sub-exposures, defocus, or use a
neutral-density filter. Answering either with a bare number would
hide which lever to pull. The plan also reports the derived
zeropoint beside the measured one from the latest throughput
measurement, so a calculator input that has drifted away from the
photometric record is visible in the same payload. Extinction is
applied only with a declared airmass, from the measurement or an
explicit coefficient; an airmass with no extinction source is
refused rather than silently treated as a transparent sky. The
aperture is declared in whole pixels, so read and dark noise scale
with the extraction the observer actually plans to use.
"""

from __future__ import annotations

import math

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_optics as vo
from astrovault.detector import get_characterisation
from astrovault.detector_snr import DEFAULT_REFERENCE_FLUX_E_PER_S, exposure_snr
from astrovault.errors import refuse, state
from astrovault.store import Store
from astrovault.throughput import latest_throughput
from astrovault.vocab_registry import EXPOSURE_FILTERS


def sky_rate_milli_e_per_s_per_pixel(
    *,
    sky_brightness_milli_mag_per_arcsec2: int,
    pixel_scale_milli_arcsec: int,
    throughput_bps: int,
    reference_flux_e_per_s: int = DEFAULT_REFERENCE_FLUX_E_PER_S,
) -> int:
    """Sky electrons/s/pixel in milli-units, from sky brightness."""
    pixel_area = (pixel_scale_milli_arcsec / 1000) ** 2
    rate = (
        reference_flux_e_per_s
        * 10 ** (-0.4 * sky_brightness_milli_mag_per_arcsec2 / 1000)
        * pixel_area
        * (throughput_bps / 10_000)
    )
    return round(rate * 1000)


def required_exposure(
    *,
    target_snr_milli: int,
    magnitude_milli: int,
    throughput_bps: int,
    sky_brightness_milli_mag_per_arcsec2: int,
    pixel_scale_milli_arcsec: int,
    extinction_milli_mag: int = 0,
    reference_flux_e_per_s: int = DEFAULT_REFERENCE_FLUX_E_PER_S,
    read_noise_milli_e: int = 0,
    dark_micro_e_per_s_per_pixel: int = 0,
    aperture_pixels: int = 1,
    max_seconds: int = vo.EXPOSURE_DEFAULT_MAX_SECONDS,
    full_well_electrons: int | None = None,
) -> dict[str, object]:
    """Whole seconds needed for the target SNR; see module docstring."""
    target_snr_milli = vn.require_int(
        target_snr_milli,
        "target_snr_milli",
        minimum=vo.EXPOSURE_MIN_TARGET_SNR_MILLI,
        maximum=vo.EXPOSURE_MAX_TARGET_SNR_MILLI,
    )
    magnitude_milli = vn.require_int(
        magnitude_milli, "magnitude_milli", minimum=-10_000, maximum=40_000
    )
    throughput_bps = vn.require_int(throughput_bps, "throughput_bps", minimum=1, maximum=10_000)
    sky_brightness = vn.require_int(
        sky_brightness_milli_mag_per_arcsec2,
        "sky_brightness_milli_mag_per_arcsec2",
        minimum=vo.IQ_MIN_SKY_BRIGHTNESS_MILLI_MAG,
        maximum=vo.IQ_MAX_SKY_BRIGHTNESS_MILLI_MAG,
    )
    pixel_scale = vn.require_int(
        pixel_scale_milli_arcsec,
        "pixel_scale_milli_arcsec",
        minimum=1,
        maximum=vo.EXPOSURE_MAX_PIXEL_SCALE_MILLI_ARCSEC,
    )
    extinction_milli_mag = vn.require_int(
        extinction_milli_mag, "extinction_milli_mag", minimum=0, maximum=20_000
    )
    max_seconds = vn.require_int(max_seconds, "max_seconds", minimum=1, maximum=604_800)
    full_well = vn.optional_int(
        full_well_electrons, "full_well_electrons", minimum=1, maximum=10**12
    )
    effective_magnitude = magnitude_milli + extinction_milli_mag
    sky_milli = sky_rate_milli_e_per_s_per_pixel(
        sky_brightness_milli_mag_per_arcsec2=sky_brightness,
        pixel_scale_milli_arcsec=pixel_scale,
        throughput_bps=throughput_bps,
        reference_flux_e_per_s=reference_flux_e_per_s,
    )
    signal_rate = (
        reference_flux_e_per_s
        * 10 ** (-0.4 * effective_magnitude / 1000)
        * (throughput_bps / 10_000)
    )
    background_rate = aperture_pixels * (
        sky_milli / 1000 + dark_micro_e_per_s_per_pixel / 1_000_000
    )
    read_variance = aperture_pixels * (read_noise_milli_e / 1000) ** 2
    target = target_snr_milli / 1000
    # Positive root of s^2 t^2 - R^2 (s+b) t - R^2 * read_var = 0.
    linear = target**2 * (signal_rate + background_rate)
    discriminant = linear**2 + 4 * signal_rate**2 * target**2 * read_variance
    exact_seconds = (linear + math.sqrt(discriminant)) / (2 * signal_rate**2)
    required = max(1, math.ceil(exact_seconds - 1e-9 * max(1.0, exact_seconds)))
    if full_well is not None and signal_rate * required / aperture_pixels > full_well:
        raise state(
            "snr_unreachable_saturation",
            f"reaching SNR {vn.format_milli(target_snr_milli)} needs about "
            f"{required} s, but the signal per pixel would exceed the "
            f"full well of {full_well} electrons; stack shorter exposures",
        )
    if required > max_seconds:
        raise state(
            "snr_unreachable",
            f"reaching SNR {vn.format_milli(target_snr_milli)} needs about "
            f"{required} s, beyond the maximum exposure of {max_seconds} s",
        )

    def snr_at(seconds: int) -> int:
        result = exposure_snr(
            magnitude_milli=effective_magnitude,
            exposure_milliseconds=seconds * 1000,
            throughput_bps=throughput_bps,
            reference_flux_e_per_s=reference_flux_e_per_s,
            sky_milli_e_per_s_per_pixel=sky_milli,
            dark_micro_e_per_s_per_pixel=dark_micro_e_per_s_per_pixel,
            read_noise_milli_e=read_noise_milli_e,
            aperture_pixels=aperture_pixels,
        )
        value = result["snr_milli"]
        assert isinstance(value, int)  # noqa: S101 - calculator contract
        return value

    zeropoint_milli = round(2500 * math.log10(reference_flux_e_per_s * throughput_bps / 10_000))
    return {
        "required_seconds": required,
        "target_snr_milli": target_snr_milli,
        "target_snr": vn.format_milli(target_snr_milli),
        "magnitude": vn.format_milli(magnitude_milli),
        "extinction_milli_mag": extinction_milli_mag,
        "effective_magnitude": vn.format_milli(effective_magnitude),
        "throughput_bps": throughput_bps,
        "sky_brightness_milli_mag_per_arcsec2": sky_brightness,
        "pixel_scale_milli_arcsec": pixel_scale,
        "aperture_pixels": aperture_pixels,
        "reference_flux_e_per_s": reference_flux_e_per_s,
        "signal_milli_e_per_s": round(signal_rate * 1000),
        "sky_milli_e_per_s_per_pixel": sky_milli,
        "read_noise_milli_e": read_noise_milli_e,
        "dark_micro_e_per_s_per_pixel": dark_micro_e_per_s_per_pixel,
        "derived_zeropoint_milli_mag": zeropoint_milli,
        "snr_at_required_milli": snr_at(required),
        "snr_one_second_less_milli": snr_at(required - 1) if required > 1 else None,
        "max_seconds": max_seconds,
    }


def exposure_plan(
    store: Store,
    *,
    instrument_code: str,
    filter_name: str,
    magnitude: str | int,
    target_snr: str | int,
    sky_brightness: str | int,
    pixel_scale: str | int,
    detector_code: str | None = None,
    throughput_bps: int | None = None,
    airmass: str | int | None = None,
    extinction: str | int | None = None,
    aperture_pixels: int = 1,
    max_seconds: int = vo.EXPOSURE_DEFAULT_MAX_SECONDS,
    reference_flux_e_per_s: int | None = None,
    read_noise_milli_e: int | None = None,
    dark_micro_e_per_s_per_pixel: int | None = None,
) -> dict[str, object]:
    """Required exposure using measured throughput and detector figures.

    Throughput comes from the latest measurement for the instrument
    and filter unless explicitly overridden; the measured zeropoint
    rides beside the derived one. Detector read noise, dark current,
    and full well come from a characterisation when named, with
    explicit noise figures overriding it. Extinction applies only
    when an airmass is declared, from the measurement or explicitly.
    """
    instrument_code = vt.require_code(instrument_code, "instrument_code")
    filter_name = vt.require_choice(filter_name, EXPOSURE_FILTERS, "filter_name")
    store.fetch("instruments", instrument_code, "instrument")
    measurement = latest_throughput(store, instrument_code, filter_name)
    if throughput_bps is None:
        if measurement is None:
            raise state(
                "throughput_not_measured",
                f"instrument {instrument_code} has no {filter_name} "
                "throughput measurement; record one or pass --throughput-bps",
            )
        throughput = int(measurement["throughput_bps"])
    else:
        throughput = vn.require_int(throughput_bps, "throughput_bps", minimum=1, maximum=10_000)
    extinction_milli_mag = 0
    if extinction is not None and airmass is None:
        raise refuse("airmass_required", "--extinction needs --airmass to apply against")
    if airmass is not None:
        airmass_milli = vn.require_int(
            vn.parse_decimal_milli(airmass, "airmass"),
            "airmass_milli",
            minimum=1000,
            maximum=vo.EXPOSURE_MAX_AIRMASS_MILLI,
        )
        if extinction is not None:
            extinction_per_airmass = vn.require_int(
                vn.parse_decimal_milli(extinction, "extinction"),
                "extinction_milli_mag_per_airmass",
                minimum=0,
                maximum=vo.MAX_EXTINCTION_MILLI_MAG_PER_AIRMASS,
            )
        elif (
            measurement is not None and measurement["extinction_milli_mag_per_airmass"] is not None
        ):
            extinction_per_airmass = int(measurement["extinction_milli_mag_per_airmass"])
        else:
            raise refuse(
                "extinction_unknown",
                "no extinction coefficient is measured for this "
                "instrument/filter; pass --extinction with --airmass",
            )
        extinction_milli_mag = vn.round_half_even_div(extinction_per_airmass * airmass_milli, 1000)
    detector = get_characterisation(store, detector_code) if detector_code else None
    plan = required_exposure(
        target_snr_milli=vn.parse_decimal_milli(target_snr, "target_snr"),
        magnitude_milli=vn.parse_decimal_milli(magnitude, "magnitude"),
        throughput_bps=throughput,
        sky_brightness_milli_mag_per_arcsec2=vn.parse_decimal_milli(
            sky_brightness, "sky_brightness"
        ),
        pixel_scale_milli_arcsec=vn.parse_decimal_milli(pixel_scale, "pixel_scale"),
        extinction_milli_mag=extinction_milli_mag,
        reference_flux_e_per_s=(
            reference_flux_e_per_s
            if reference_flux_e_per_s is not None
            else DEFAULT_REFERENCE_FLUX_E_PER_S
        ),
        read_noise_milli_e=(
            read_noise_milli_e
            if read_noise_milli_e is not None
            else int(detector["read_noise_milli"])
            if detector is not None
            else 0
        ),
        dark_micro_e_per_s_per_pixel=(
            dark_micro_e_per_s_per_pixel
            if dark_micro_e_per_s_per_pixel is not None
            else int(detector["dark_current_micro"])
            if detector is not None
            else 0
        ),
        aperture_pixels=aperture_pixels,
        max_seconds=max_seconds,
        full_well_electrons=int(detector["full_well_electrons"]) if detector else None,
    )
    plan["instrument_code"] = instrument_code
    plan["filter_name"] = filter_name
    plan["throughput_measured_on"] = measurement["measured_on"] if measurement else None
    plan["measured_zeropoint_milli_mag"] = (
        int(measurement["zeropoint_milli_mag"]) if measurement else None
    )
    derived = plan["derived_zeropoint_milli_mag"]
    assert isinstance(derived, int)  # noqa: S101 - calculator contract
    plan["zeropoint_delta_milli_mag"] = (
        int(measurement["zeropoint_milli_mag"]) - derived if measurement else None
    )
    plan["detector_code"] = detector_code
    plan["detector_status"] = detector["status"] if detector else None
    return plan
