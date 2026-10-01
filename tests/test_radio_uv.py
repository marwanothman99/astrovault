"""Uv rotation and coverage metrics against hand-computed cases.

At latitude zero, declination zero, and hour angle zero the
sky-plane axes align with east and north, so a 300 m east
baseline is pure u and a 400 m north baseline is pure v; the
triangle fixture's longest projected baseline is its 500 m
hypotenuse. Expected radii and beam are recomputed here from
``lambda = c / f`` and ``206265 / max_uv`` independently of
the implementation's rotation code.
"""

from __future__ import annotations

import math

from astrovault import radio_antennas, radio_arrays, radio_uv
from astrovault.errors import ValidationError
from astrovault.radio_baselines import Baseline, uvw_wavelengths
from astrovault.store import Store
from tests.conftest import ACTOR, make_site, raises_code
from tests.test_radio_antennas import make_antenna
from tests.test_radio_arrays import make_array, seed_triangle

C = 299_792_458


def test_uvw_known_baseline_cases() -> None:
    east = Baseline("a", "b", 1_000_000, 0, 0)
    u, v, w = uvw_wavelengths(
        east,
        latitude_milli_deg=0,
        declination_milli_deg=0,
        hour_angle_milli_hours=0,
        frequency_milli_mhz=299_792,
    )
    # Wavelength is c / 299.792 MHz, a hair over one metre.
    assert round(u * 1000) == round(1000 * 299_792_000 / C * 1000)
    assert abs(v) < 1e-9 and abs(w) < 1e-9
    north = Baseline("a", "c", 0, 1_000_000, 0)
    u, v, w = uvw_wavelengths(
        north,
        latitude_milli_deg=0,
        declination_milli_deg=0,
        hour_angle_milli_hours=0,
        frequency_milli_mhz=299_792,
    )
    assert abs(u) < 1e-9 and round(v) == 1000 and abs(w) < 1e-9
    # At the pole six hours from transit, east rotates into v.
    u, v, w = uvw_wavelengths(
        east,
        latitude_milli_deg=0,
        declination_milli_deg=90_000,
        hour_angle_milli_hours=6_000,
        frequency_milli_mhz=299_792,
    )
    assert abs(u) < 1e-6 and round(v) == 1000 and abs(w) < 1e-6
    # Source at zenith (dec = latitude, H = 0): up is pure w.
    up = Baseline("a", "d", 0, 0, 500_000)
    u, v, w = uvw_wavelengths(
        up,
        latitude_milli_deg=30_000,
        declination_milli_deg=30_000,
        hour_angle_milli_hours=0,
        frequency_milli_mhz=299_792,
    )
    assert abs(u) < 1e-9 and abs(v) < 1e-9 and round(w) == 500


def test_snapshot_coverage_triangle(radio_store: Store) -> None:
    seed_triangle(radio_store)
    report = radio_uv.uv_coverage(
        radio_store,
        "array-1",
        grid_size=4,
        declination_deg="0",
        frequency_mhz="1420.406",
        latitude_deg="0",
    )
    wavelength = C / 1_420_406_000
    max_uv = 500 / wavelength
    assert report["ok"] is True and report["mode"] == "snapshot"
    assert report["uv_points"] == 6 and report["baseline_count"] == 3
    assert report["max_uv_radius_milli_wavelengths"] == round(max_uv * 1000)
    assert report["min_uv_radius_milli_wavelengths"] == round(300 / wavelength * 1000)
    assert report["beam_milli_arcsec"] == round(206_265_000 / max_uv)
    # Six conjugate points occupy six distinct cells of the 4x4 grid.
    assert report["occupied_grid_cells"] == 6
    assert report["filling_factor_bps"] == 3750
    assert report["latitude_source"] == "stated"


def test_synthesis_coverage_and_site_latitude(radio_store: Store) -> None:
    seed_triangle(radio_store)
    report = radio_uv.uv_coverage(
        radio_store,
        "array-1",
        declination_milli_deg=-30_200,
        frequency_milli_mhz=1_420_406,
        ha_start_hours="-1",
        ha_end_hours="1",
        ha_step_hours="1",
    )
    assert report["mode"] == "synthesis" and report["ha_samples"] == 3
    assert report["uv_points"] == 18
    assert report["latitude_milli_deg"] == -30_200
    assert report["latitude_source"] == "site:cerro-alto"
    assert report["ok"] is True


def test_coverage_excludes_non_operational(radio_store: Store) -> None:
    seed_triangle(radio_store)
    radio_antennas.set_antenna_status(radio_store, actor=ACTOR, code="ant-c", status="maintenance")
    report = radio_uv.uv_coverage(
        radio_store,
        "array-1",
        declination_deg="0",
        frequency_mhz="1420.406",
        latitude_deg="0",
    )
    assert report["operational_antenna_count"] == 2
    assert report["excluded_antenna_count"] == 1
    assert report["baseline_count"] == 1 and report["uv_points"] == 2


def test_coverage_insufficient_and_multi_site(radio_store: Store) -> None:
    make_antenna(radio_store)
    make_array(radio_store)
    radio_arrays.add_antenna(radio_store, actor=ACTOR, code="array-1", antenna_code="ant-1")
    report = radio_uv.uv_coverage(
        radio_store, "array-1", declination_deg="0", frequency_mhz="1420.406"
    )
    assert report["ok"] is False
    assert report["reason"] == "insufficient_operational_antennas"
    assert report["beam_milli_arcsec"] is None
    make_site(radio_store, "other-site", name="Other", latitude_deg=10.0)
    make_antenna(radio_store, "ant-2", site_code="other-site", east_m="100")
    radio_arrays.add_antenna(radio_store, actor=ACTOR, code="array-1", antenna_code="ant-2")
    with raises_code(ValidationError, "latitude_required", 2):
        radio_uv.uv_coverage(radio_store, "array-1", declination_deg="0", frequency_mhz="1420.406")
    report = radio_uv.uv_coverage(
        radio_store,
        "array-1",
        declination_deg="0",
        frequency_mhz="1420.406",
        latitude_deg="-20",
    )
    assert report["ok"] is True and report["latitude_milli_deg"] == -20_000


def test_coverage_refusals(radio_store: Store) -> None:
    seed_triangle(radio_store)
    base = {"declination_deg": "0", "frequency_mhz": "1420.406"}
    with raises_code(ValidationError, "out_of_range", 2):
        radio_uv.uv_coverage(radio_store, "array-1", declination_deg="91", frequency_mhz="1")
    with raises_code(ValidationError, "invalid_hour_angle_range", 2):
        radio_uv.uv_coverage(radio_store, "array-1", **base, ha_start_hours="2", ha_end_hours="1")
    with raises_code(ValidationError, "blank_field", 2):
        radio_uv.uv_coverage(radio_store, "array-1", **base, ha_start_hours="-1", ha_end_hours="1")
    with raises_code(ValidationError, "too_many_uv_samples", 2):
        radio_uv.uv_coverage(
            radio_store,
            "array-1",
            **base,
            ha_start_hours="-12",
            ha_end_hours="12",
            ha_step_milli_hours=1,
        )
    with raises_code(ValidationError, "out_of_range", 2):
        radio_uv.uv_coverage(radio_store, "array-1", grid_size=3, **base)
    assert math.isclose(206_265 / 1000, 206.265)
