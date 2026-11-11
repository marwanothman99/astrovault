"""Uv coverage reports: snapshot and synthesis metrics for an array.

Given an array, a target declination, a frequency, and an hour
angle range with a step, the report rotates every operational
member baseline into the sky plane at each sampled hour angle
(see ``radio_baselines`` for the documented rotation) and
summarises the coverage an imager would inherit: how many uv
points (each sample counted with its conjugate ``(-u, -v)``,
because a real sky gives both), the maximum uv radius in
wavelengths, the synthesised-beam approximation
``206265 / max_uv`` arcseconds, and a filling factor -- the
share of a deterministic square grid over
``[-max_uv, max_uv]`` on both axes that at least one point
lands in, in floored basis points. One sampled hour angle is a
snapshot; several are an Earth-rotation synthesis, and the
report names which it computed rather than letting the reader
guess from the range.

Latitude comes from the array's own geography: when every
operational member stands at one site, that site's declared
latitude is the rotation latitude and the payload says so.
When members span sites, or the operator states a latitude
explicitly, the stated value wins -- a very-long-baseline array
has no single latitude, and pretending otherwise would rotate
every baseline around the wrong pole. A multi-site array with
no stated latitude is refused, not guessed.

Approximations are stated in every payload: geometric uv
coordinates at the stated latitude and declination, no
precession or Earth-orientation correction, beam as the
longest-baseline diffraction scale rather than a fitted
point-spread function, and filling factor as grid occupancy at
the stated grid size rather than a sensitivity-weighted
measure. Fewer than two operational antennas, or a zero
maximum radius, answers ``ok: false`` with the reason and
exits partial: the array exists, the coverage does not.

Reading a coverage report
------------------------
The filling factor rewards many baselines spread over the uv
plane and punishes a single long baseline, however fine its
beam: one pair of dishes occupies two grid cells at any grid
size, and the basis points say so plainly. Comparing two
arrays therefore wants the same grid size, the same
declination, and the same hour-angle span, or the comparison
measures the report parameters instead of the hardware. The
minimum uv radius matters beside the maximum: a coverage hole
at the centre means no sensitivity to the largest angular
scales, and a synthesis that fills the outer plane while
leaving the centre empty will still miss extended emission.
Snapshot mode exists for scheduling questions -- what does
the array see in the next ten minutes -- while synthesis
answers design questions about a full track; naming the mode
in the payload keeps a snapshot's sparse plane from being
quoted as the array's capability.
"""

from __future__ import annotations

import math
from collections.abc import Mapping

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_radio as vr
from astrovault.errors import refuse
from astrovault.exact_quantities import milli_quantity, optional_milli_quantity, reject_unknown_fields
from astrovault.radio_arrays import member_positions
from astrovault.radio_baselines import baselines_of, beam_milli_arcsec, uvw_wavelengths
from astrovault.store import Store

QUANTITY_FIELDS = (
    "declination_deg",
    "declination_milli_deg",
    "frequency_mhz",
    "frequency_milli_mhz",
    "latitude_deg",
    "latitude_milli_deg",
    "ha_start_hours",
    "ha_start_milli_hours",
    "ha_end_hours",
    "ha_end_milli_hours",
    "ha_step_hours",
    "ha_step_milli_hours",
)

APPROXIMATION = (
    "geometric uv at stated latitude/declination; no precession or "
    "Earth-orientation correction; beam is 206265/max_uv arcsec, the "
    "longest-baseline diffraction scale, not a fitted PSF; filling "
    "factor is unweighted grid occupancy at the stated grid size"
)


def _latitude(store: Store, site_codes: list[str], stated_milli_deg: int | None) -> tuple[int, str]:
    """Rotation latitude: stated, else the single member site's."""
    if stated_milli_deg is not None:
        return stated_milli_deg, "stated"
    if len(site_codes) != 1:
        raise refuse(
            "latitude_required",
            "array members span multiple sites; state latitude_deg for the uv rotation",
        )
    site = store.fetch("sites", site_codes[0], "site")
    return round(float(site["latitude_deg"]) * 1000), f"site:{site_codes[0]}"


def _hour_angles(inputs: Mapping[str, object]) -> list[int]:
    """Sampled hour angles in milli-hours, start to end inclusive."""
    start = milli_quantity(
        inputs,
        "ha_start_hours",
        "ha_start_milli_hours",
        bounds=(vr.MIN_HOUR_ANGLE_MILLI_HOURS, vr.MAX_HOUR_ANGLE_MILLI_HOURS),
        default=0,
    )
    end = milli_quantity(
        inputs,
        "ha_end_hours",
        "ha_end_milli_hours",
        bounds=(vr.MIN_HOUR_ANGLE_MILLI_HOURS, vr.MAX_HOUR_ANGLE_MILLI_HOURS),
        default=start,
    )
    if end < start:
        raise refuse(
            "invalid_hour_angle_range",
            f"ha_end {vn.format_milli(end)}h is before ha_start {vn.format_milli(start)}h",
        )
    if end == start:
        return [start]
    step = milli_quantity(
        inputs,
        "ha_step_hours",
        "ha_step_milli_hours",
        bounds=(vr.MIN_HOUR_ANGLE_STEP_MILLI_HOURS, vr.MAX_HOUR_ANGLE_STEP_MILLI_HOURS),
    )
    samples = (end - start) // step + 1
    if samples > vr.MAX_UV_SAMPLES:
        raise refuse(
            "too_many_uv_samples",
            f"hour angle range/step gives {samples} samples; at most {vr.MAX_UV_SAMPLES}",
        )
    return [start + index * step for index in range(samples)]


def uv_coverage(
    store: Store, code: str, *, grid_size: int = vr.DEFAULT_GRID_SIZE, **quantities: object
) -> dict[str, object]:
    """Coverage metrics for one array at a declination and frequency."""
    code = vt.require_code(code)
    reject_unknown_fields(quantities, QUANTITY_FIELDS)
    grid_size = vn.require_int(
        grid_size, "grid_size", minimum=vr.MIN_GRID_SIZE, maximum=vr.MAX_GRID_SIZE
    )
    declination = milli_quantity(
        quantities,
        "declination_deg",
        "declination_milli_deg",
        bounds=(vr.MIN_DECLINATION_MILLI_DEG, vr.MAX_DECLINATION_MILLI_DEG),
    )
    frequency = milli_quantity(
        quantities,
        "frequency_mhz",
        "frequency_milli_mhz",
        bounds=(vr.MIN_FREQUENCY_MILLI_MHZ, vr.MAX_FREQUENCY_MILLI_MHZ),
    )
    stated_latitude = optional_milli_quantity(
        quantities,
        "latitude_deg",
        "latitude_milli_deg",
        bounds=(vr.MIN_LATITUDE_MILLI_DEG, vr.MAX_LATITUDE_MILLI_DEG),
    )
    hour_angles = _hour_angles(quantities)
    store.fetch("antenna_arrays", code, "antenna_array")
    positions = member_positions(store, code)
    operational = [item for item in positions if item.status == "operational"]
    site_codes = sorted({item.site_code for item in operational})
    if len(operational) < 2 and stated_latitude is None and len(site_codes) != 1:
        latitude, latitude_source = None, "unresolved"
    else:
        latitude, latitude_source = _latitude(store, site_codes, stated_latitude)
    baselines = baselines_of(operational)
    payload: dict[str, object] = {
        "array_code": code,
        "mode": "snapshot" if len(hour_angles) == 1 else "synthesis",
        "declination_milli_deg": declination,
        "declination_deg": vn.format_milli(declination),
        "frequency_milli_mhz": frequency,
        "frequency_mhz": vn.format_milli(frequency),
        "latitude_milli_deg": latitude,
        "latitude_deg": vn.format_milli(latitude) if latitude is not None else None,
        "latitude_source": latitude_source,
        "ha_start_milli_hours": hour_angles[0],
        "ha_end_milli_hours": hour_angles[-1],
        "ha_samples": len(hour_angles),
        "antenna_count": len(positions),
        "operational_antenna_count": len(operational),
        "excluded_antenna_count": len(positions) - len(operational),
        "baseline_count": len(baselines),
        "grid_size": grid_size,
        "approximation": APPROXIMATION,
    }
    if len(operational) < 2:
        return {
            **payload,
            "ok": False,
            "reason": "insufficient_operational_antennas",
            "uv_points": 0,
            "max_uv_radius_milli_wavelengths": 0,
            "beam_milli_arcsec": None,
            "beam_arcsec": None,
            "filling_factor_bps": 0,
        }
    assert latitude is not None  # noqa: S101 - resolved above for >=2 antennas
    points: list[tuple[float, float]] = []
    max_radius = 0.0
    min_radius = math.inf
    for baseline in baselines:
        for hour_angle in hour_angles:
            u, v, _w = uvw_wavelengths(
                baseline,
                latitude_milli_deg=latitude,
                declination_milli_deg=declination,
                hour_angle_milli_hours=hour_angle,
                frequency_milli_mhz=frequency,
            )
            points.append((u, v))
            points.append((-u, -v))
            radius = math.hypot(u, v)
            max_radius = max(max_radius, radius)
            min_radius = min(min_radius, radius)
    beam = beam_milli_arcsec(max_radius)
    occupied: set[tuple[int, int]] = set()
    if max_radius > 0:
        span = 2 * max_radius
        for u, v in points:
            cell_u = min(grid_size - 1, int((u + max_radius) / span * grid_size))
            cell_v = min(grid_size - 1, int((v + max_radius) / span * grid_size))
            occupied.add((cell_u, cell_v))
    payload.update(
        {
            "ok": beam is not None,
            "reason": None if beam is not None else "zero_uv_radius",
            "uv_points": len(points),
            "max_uv_radius_milli_wavelengths": round(max_radius * 1000),
            "max_uv_radius_wavelengths": vn.format_milli(round(max_radius * 1000)),
            "min_uv_radius_milli_wavelengths": round(min_radius * 1000),
            "beam_milli_arcsec": beam,
            "beam_arcsec": vn.format_milli(beam) if beam is not None else None,
            "occupied_grid_cells": len(occupied),
            "filling_factor_bps": len(occupied) * 10_000 // (grid_size * grid_size),
        }
    )
    return payload
