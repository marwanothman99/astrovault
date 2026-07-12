"""Follow-up prioritisation: which candidate to chase next, and why.

Every candidate/confirmed planet is judged on its next observable
transit at one site inside a horizon: coverage of that window
(darkness and altitude, as in ``transit_observability``), a depth
signal-to-noise estimate for the observable portion, and a status
term favouring candidates still needing confirmation. The score is
declared basis points (``vocab_exoplanets``), reported with its
components, so the ranking can be argued with rather than merely
obeyed. Candidates with no observable transit in the horizon rank
after those with one, with the reason stated.

Depth SNR reuses the throughput/exposure model: the photometric
SNR of the target over the observable minutes (latest measured
throughput for the instrument/filter unless overridden, sky from
the declared brightness and pixel scale) scaled by the transit
depth fraction — a box transit at full depth under white noise.
Red noise, limb darkening, and partial ingress all make the real
figure worse; it is a ranking estimate, not a detection promise.

The score weights are policy, declared in one place and echoed
in every payload: coverage and depth SNR each carry 4000 of
10000 basis points, status carries the rest, favouring
candidates (2000) over confirmed planets (1200) because
follow-up time usually buys more information on an unconfirmed
signal. A network that disagrees changes the constants in
``vocab_exoplanets`` and every ranking follows; the components
in each record show exactly how a rank was earned under the
weights in force. Depth SNR saturates at 10 because beyond a
secure detection, extra SNR should not outrank coverage or
confirmation need. Only the next observable window is judged:
a candidate whose next window is poor but whose following
window is perfect ranks on the poor one, which is the honest
answer to "what should we book next" and keeps the scan
bounded. Candidates with no observable window, or no SNR
estimate, are listed with reasons rather than dropped, and
the report is partial while any stand — a silent omission
would look exactly like a candidate that does not exist.
False-positive and retired candidates are excluded entirely:
they need no follow-up, and their absence is by status, which
the candidate list shows.

A note on what the ranking is not: it is not a scheduler. It
does not check telescope availability, weather, moon phase,
or competing programmes, and it does not reserve anything.
It answers the narrower question an operator asks before
scheduling — given this site and instrument, which candidate
most deserves the next window — and leaves the booking to
the run machinery. The horizon defaults to 30 days because
that is a typical observing-block planning cycle; a 90-day
maximum keeps the scan honest for short-period candidates,
whose windows number in the thousands over a season. Filter
choice matters through the throughput measurement: the SNR
estimate uses the latest measurement for the requested
filter, so a stale measurement produces a stale ranking,
and the payload names the measurement date it used.
"""

from __future__ import annotations

from datetime import datetime, timezone

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_exoplanets as vx
from astrovault import vocab_optics as vo
from astrovault.detector_snr import exposure_snr
from astrovault.exposure_calc import sky_rate_milli_e_per_s_per_pixel
from astrovault.registry_list import page_bounds
from astrovault.store import Row, Store
from astrovault.throughput import latest_throughput
from astrovault.transit_ephemeris import cycles_between, datetime_to_micro_days
from astrovault.transit_observability import require_site, transit_coverage
from astrovault.validation_dates import parse_as_of_date
from astrovault.vocab_registry import EXPOSURE_FILTERS


def _next_observable(
    candidate: Row,
    target: Row,
    site: Row,
    start_micro: int,
    horizon_days: int,
    min_altitude_deg: float,
) -> tuple[Row | None, str | None]:
    """First window in the horizon with positive coverage, or a reason.

    Windows are judged in cycle order, not coverage order: the
    question is when the next usable transit occurs, and a
    later perfect window does not make an earlier adequate one
    disappear from the schedule.

    Scans chronologically and stops at the first observable
    window; the scan cap bounds short-period candidates, and
    hitting it is reported distinctly from a horizon with no
    observable window at all.
    """
    end_micro = start_micro + horizon_days * vx.MICRO_DAYS_PER_DAY
    first, last = cycles_between(candidate, start_micro, end_micro)
    scanned_last = min(last, first + vx.MAX_OBSERVABLE_SCAN - 1)
    for cycle in range(first, scanned_last + 1):
        record = transit_coverage(candidate, target, site, cycle, min_altitude_deg)
        if int(record["coverage_bps"]) > 0:
            return record, None
    if last > scanned_last:
        return None, "scan_cap_reached"
    return None, "no_observable_transit_in_horizon"


def _depth_snr_milli(
    candidate: Row,
    target: Row,
    window: Row,
    *,
    throughput_bps: int,
    sky_brightness_milli: int,
    pixel_scale_milli: int,
    aperture_pixels: int,
) -> int:
    """Depth SNR of the observable portion, in milli-units.

    Photometric SNR over the observable minutes from the
    exposure model, scaled by the depth fraction. Sky rate is
    derived from brightness and pixel scale at the same
    throughput, so the estimate is internally consistent with
    ``throughput exposure`` for the same instrument and filter.
    """
    magnitude_milli = round(float(target["magnitude"]) * 1000)
    sky_milli = sky_rate_milli_e_per_s_per_pixel(
        sky_brightness_milli_mag_per_arcsec2=sky_brightness_milli,
        pixel_scale_milli_arcsec=pixel_scale_milli,
        throughput_bps=throughput_bps,
    )
    photometric = exposure_snr(
        magnitude_milli=magnitude_milli,
        exposure_milliseconds=max(1, int(window["observable_milli_minutes"]) * 60),
        throughput_bps=throughput_bps,
        sky_milli_e_per_s_per_pixel=sky_milli,
        aperture_pixels=aperture_pixels,
    )
    snr_milli = photometric["snr_milli"]
    assert isinstance(snr_milli, int)  # noqa: S101 - calculator contract
    return vn.round_half_even_div(snr_milli * int(candidate["depth_ppm"]), 1_000_000)


def followup_priority(
    store: Store,
    *,
    site_code: str,
    instrument_code: str,
    filter_name: str = "V",
    from_date: str | None = None,
    horizon_days: int = vx.DEFAULT_PRIORITY_HORIZON_DAYS,
    min_altitude_deg: float = vx.DEFAULT_MIN_ALTITUDE_DEG,
    throughput_bps: int | None = None,
    sky_brightness: str | int = vx.DEFAULT_SKY_BRIGHTNESS,
    pixel_scale: str | int = vx.DEFAULT_PIXEL_SCALE,
    aperture_pixels: int = 25,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, object]:
    """Ranked follow-up list; partial while any candidate lacks a window/SNR."""
    site = require_site(store, site_code)
    instrument_code = vt.require_code(instrument_code, "instrument_code")
    store.fetch("instruments", instrument_code, "instrument")
    filter_name = vt.require_choice(filter_name, EXPOSURE_FILTERS, "filter_name")
    horizon = vn.require_int(
        horizon_days, "horizon_days", minimum=1, maximum=vx.MAX_PRIORITY_HORIZON_DAYS
    )
    altitude_limit = vn.require_float(
        min_altitude_deg, "min_altitude_deg", minimum=0.0, maximum=90.0
    )
    sky_milli_mag = vn.require_int(
        vn.parse_decimal_milli(sky_brightness, "sky_brightness"),
        "sky_brightness_milli_mag",
        minimum=vo.IQ_MIN_SKY_BRIGHTNESS_MILLI_MAG,
        maximum=vo.IQ_MAX_SKY_BRIGHTNESS_MILLI_MAG,
    )
    pixel_milli = vn.require_int(
        vn.parse_decimal_milli(pixel_scale, "pixel_scale"),
        "pixel_scale_milli_arcsec",
        minimum=1,
        maximum=vo.EXPOSURE_MAX_PIXEL_SCALE_MILLI_ARCSEC,
    )
    aperture = vn.require_int(aperture_pixels, "aperture_pixels", minimum=1, maximum=1_000_000)
    limit, offset = page_bounds(limit, offset)
    measurement = latest_throughput(store, instrument_code, filter_name)
    if throughput_bps is not None:
        throughput: int | None = vn.require_int(
            throughput_bps, "throughput_bps", minimum=1, maximum=10_000
        )
    elif measurement is not None:
        throughput = int(measurement["throughput_bps"])
    else:
        throughput = None
    starts = parse_as_of_date(from_date)
    start_micro = datetime_to_micro_days(
        datetime(starts.year, starts.month, starts.day, tzinfo=timezone.utc)
    )
    candidates = store.query(
        "SELECT * FROM planet_candidates WHERE status IN ('candidate', 'confirmed') "
        "ORDER BY code"
    )
    records: list[Row] = []
    for candidate in candidates:
        target = store.fetch("targets", str(candidate["target_code"]), "target")
        window, reason = _next_observable(
            candidate, target, site, start_micro, horizon, altitude_limit
        )
        depth_snr: int | None = None
        snr_reason: str | None = None
        if window is not None:
            if throughput is None:
                snr_reason = "throughput_not_measured"
            elif target["magnitude"] is None:
                snr_reason = "target_magnitude_unknown"
            else:
                depth_snr = _depth_snr_milli(
                    candidate,
                    target,
                    window,
                    throughput_bps=throughput,
                    sky_brightness_milli=sky_milli_mag,
                    pixel_scale_milli=pixel_milli,
                    aperture_pixels=aperture,
                )
        coverage = int(window["coverage_bps"]) if window else 0
        coverage_score = vx.PRIORITY_COVERAGE_WEIGHT_BPS * coverage // 10_000
        snr_score = (
            vx.PRIORITY_SNR_WEIGHT_BPS
            * min(depth_snr, vx.PRIORITY_SNR_SATURATION_MILLI)
            // vx.PRIORITY_SNR_SATURATION_MILLI
            if depth_snr is not None
            else 0
        )
        status_score = vx.PRIORITY_STATUS_WEIGHT_BPS[str(candidate["status"])]
        records.append(
            {
                "candidate_code": candidate["code"],
                "name": candidate["name"],
                "target_code": target["code"],
                "status": candidate["status"],
                "depth_ppm": candidate["depth_ppm"],
                "next_cycle": window["cycle"] if window else None,
                "next_centre_at": window["centre_at"] if window else None,
                "next_centre_micro_days": window["centre_micro_days"] if window else None,
                "coverage_bps": coverage if window else None,
                "observable_milli_minutes": (
                    window["observable_milli_minutes"] if window else None
                ),
                "depth_snr_milli": depth_snr,
                "depth_snr": vn.format_milli(depth_snr) if depth_snr is not None else None,
                "score_bps": coverage_score + snr_score + status_score,
                "coverage_score_bps": coverage_score,
                "snr_score_bps": snr_score,
                "status_score_bps": status_score,
                "reasons": [r for r in (reason, snr_reason) if r],
            }
        )
    records.sort(
        key=lambda row: (
            row["next_centre_micro_days"] is None,
            -int(row["score_bps"]),
            int(row["next_centre_micro_days"] or 0),
            str(row["candidate_code"]),
        )
    )
    for rank, row in enumerate(records, start=1):
        row["rank"] = rank
    complete = all(not row["reasons"] for row in records)
    return {
        "ok": complete,
        "site_code": site["code"],
        "instrument_code": instrument_code,
        "filter_name": filter_name,
        "from_date": starts.isoformat(),
        "horizon_days": horizon,
        "throughput_bps": throughput,
        "throughput_measured_on": measurement["measured_on"] if measurement else None,
        "score_weights_bps": {
            "coverage": vx.PRIORITY_COVERAGE_WEIGHT_BPS,
            "depth_snr": vx.PRIORITY_SNR_WEIGHT_BPS,
            "status": dict(vx.PRIORITY_STATUS_WEIGHT_BPS),
        },
        "records": records[offset : offset + limit],
        "total": len(records),
    }
