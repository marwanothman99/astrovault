"""Radio edge cases: co-located dishes, scoping, single polarisation.

These cover the corners the main radio suites state but do not
exercise: a zero-length baseline between co-located dishes, an
RFI event scoped to an array rather than a site, run-link
correction on an observation, and the sensitivity calculator
in one polarisation, where the noise rises by exactly the
square root of two against the two-polarisation figure.
"""

from __future__ import annotations

import math

import pytest

from astrovault import radio_arrays, radio_observations, radio_rfi, radio_sensitivity, radio_uv
from astrovault.errors import ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, make_target, raises_code
from tests.test_radio_antennas import make_antenna
from tests.test_radio_arrays import make_array, seed_triangle
from tests.test_radio_observations import make_observation, seed_observation
from tests.test_radio_rfi import make_rfi


def test_co_located_dishes_zero_uv_radius(radio_store: Store) -> None:
    make_antenna(radio_store, "ant-a", name="A")
    make_antenna(radio_store, "ant-b", name="B")
    make_array(radio_store)
    radio_arrays.add_antenna(radio_store, actor=ACTOR, code="array-1", antenna_code="ant-a")
    radio_arrays.add_antenna(radio_store, actor=ACTOR, code="array-1", antenna_code="ant-b")
    report = radio_uv.uv_coverage(
        radio_store, "array-1", declination_deg="0", frequency_mhz="1420.406"
    )
    assert report["ok"] is False and report["reason"] == "zero_uv_radius"
    assert report["max_uv_radius_milli_wavelengths"] == 0
    assert report["filling_factor_bps"] == 0 and report["uv_points"] == 2
    baselines = radio_arrays.baselines_report(radio_store, "array-1")
    assert baselines["min_baseline_milli_m"] == 0
    assert baselines["max_baseline_milli_m"] == 0


def test_array_scoped_rfi_event(radio_store: Store) -> None:
    seed_observation(radio_store)
    event = make_rfi(radio_store, site_code=None, array_code="array-1")
    assert event["site_code"] is None and event["array_code"] == "array-1"
    report = radio_rfi.rfi_overlap_report(radio_store, array_code="array-1")
    assert report["flagged_observations"] == 1
    rows, total = radio_rfi.list_rfi_events(radio_store, array_code="array-1")
    assert total == 1 and rows[0]["id"] == event["id"]
    with raises_code(ValidationError, "unknown_filter", 2):
        radio_rfi.list_rfi_events(radio_store, bogus="x")  # type: ignore[call-arg]


def test_observation_run_link_correction(radio_store: Store) -> None:
    seed_triangle(radio_store)
    make_target(radio_store)
    row = make_observation(radio_store)
    assert row["run_code"] is None
    with raises_code(ValidationError, "ambiguous_quantity", 2):
        radio_observations.update_observation(
            radio_store, actor=ACTOR, code="obs-1", run_code="run-9", clear_run=True
        )
    cleared = radio_observations.update_observation(
        radio_store, actor=ACTOR, code="obs-1", clear_run=True
    )
    assert cleared["run_code"] is None


def test_single_polarisation_sensitivity() -> None:
    dual = radio_sensitivity.rms_micro_jy(
        sefd_milli_jy=100_000,
        bandwidth_milli_mhz=100_000,
        integration_minutes=60,
        polarisations=2,
    )
    single = radio_sensitivity.rms_micro_jy(
        sefd_milli_jy=100_000,
        bandwidth_milli_mhz=100_000,
        integration_minutes=60,
        polarisations=1,
    )
    assert dual == 118
    assert single == round(118 * math.sqrt(2)) or single == 167
    report = radio_sensitivity.sensitivity_report(
        integration_minutes=60,
        polarisations=1,
        sefd_jy="100",
        bandwidth_mhz="100",
    )
    assert report["rms_micro_jy"] == single
    assert report["formula"] == "rms = SEFD / sqrt(n_pol * bandwidth_hz * integration_s)"


def test_line_without_channel_width() -> None:
    report = radio_sensitivity.line_report(
        rest_frequency_mhz="1420.406", observed_frequency_mhz="1420.406"
    )
    assert report["redshift_micro"] == 0 and report["velocity_milli_km_s"] == 0
    assert "velocity_resolution_milli_km_s" not in report
    with raises_code(ValidationError, "unknown_quantity_field", 2):
        radio_sensitivity.line_report(
            rest_frequency_mhz="1420", observed_frequency_mhz="1400", bogus="1"
        )


def test_array_list_status_filter_and_search(radio_store: Store) -> None:
    seed_triangle(radio_store)
    make_array(radio_store, "array-2", name="Spare Array", status="offline")
    rows, total = radio_arrays.list_arrays(radio_store, status="offline")
    assert total == 1 and rows[0]["code"] == "array-2"
    assert rows[0]["antenna_count"] == 0 and rows[0]["baseline_count"] == 0
    from astrovault.registry_list import Page

    rows, total = radio_arrays.list_arrays(radio_store, page=Page(search="Spare"))
    assert total == 1 and rows[0]["name"] == "Spare Array"
    page = radio_arrays.baselines_report(radio_store, "array-1", limit=100, offset=50)
    assert page["rows"] == [] and page["total"] == 3


def test_hour_angle_step_need_not_divide_range(radio_store: Store) -> None:
    seed_triangle(radio_store)
    coverage_kwargs = {
        "declination_milli_deg": 0,
        "frequency_milli_mhz": 1_420_406,
        "latitude_milli_deg": 0,
        "ha_start_milli_hours": -1000,
        "ha_end_milli_hours": 1000,
        "ha_step_milli_hours": 750,
    }
    report = radio_uv.uv_coverage(radio_store, "array-1", **coverage_kwargs)
    # Samples land at -1, -0.25, 0.5 hours; the next would pass the end.
    assert report["ha_samples"] == 3
    assert report["ha_start_milli_hours"] == -1000
    assert report["ha_end_milli_hours"] == 500
    assert report["mode"] == "synthesis"
    repeat = radio_uv.uv_coverage(radio_store, "array-1", **coverage_kwargs)
    assert repeat["filling_factor_bps"] == report["filling_factor_bps"]
    assert repeat["occupied_grid_cells"] == report["occupied_grid_cells"]


def test_observation_status_filter_via_page(radio_store: Store) -> None:
    seed_observation(radio_store)
    make_observation(radio_store, "obs-2", status="cancelled")
    from astrovault.registry_list import Page

    rows, total = radio_observations.list_observations(radio_store, page=Page(status="cancelled"))
    assert total == 1 and rows[0]["code"] == "obs-2"
    rows, total = radio_observations.list_observations(radio_store, page=Page(status="scheduled"))
    assert total == 1 and rows[0]["code"] == "obs-1"


def test_observation_update_window_and_band_edges(radio_store: Store) -> None:
    seed_observation(radio_store)
    row = radio_observations.update_observation(
        radio_store,
        actor=ACTOR,
        code="obs-1",
        frequency_mhz="1400",
        integration_minutes=90,
        starts_at="2027-03-01T19:30:00Z",
        ends_at="2027-03-01T22:30:00Z",
        polarisations=1,
    )
    assert row["band_low_mhz"] == "1350" and row["band_high_mhz"] == "1450"
    assert row["integration_minutes"] == 90 and row["polarisations"] == 1
    starts, ends = radio_observations.observation_window(row)
    assert starts.hour == 19 and ends.hour == 22
    with raises_code(ValidationError, "ambiguous_quantity", 2):
        radio_observations.update_observation(
            radio_store, actor=ACTOR, code="obs-1", clear_sefd=True, sefd_jy="50"
        )


def test_array_full_cap(radio_store: Store, monkeypatch: pytest.MonkeyPatch) -> None:
    import astrovault.vocab_radio as vr
    from astrovault.errors import ConflictError

    seed_triangle(radio_store)
    make_antenna(radio_store, "ant-d", name="D", east_m="10")
    monkeypatch.setattr(vr, "MAX_ARRAY_ANTENNAS", 3)
    with raises_code(ConflictError, "array_full", 1):
        radio_arrays.add_antenna(radio_store, actor=ACTOR, code="array-1", antenna_code="ant-d")


def test_rfi_event_at_other_site_does_not_apply(radio_store: Store) -> None:
    from tests.conftest import make_site

    seed_observation(radio_store)
    make_observation(radio_store, "obs-2")
    make_site(radio_store, "far-site", name="Far", latitude_deg=0.0)
    make_rfi(radio_store, site_code="far-site")
    report = radio_rfi.rfi_overlap_report(radio_store)
    assert report["ok"] is True and report["observations_checked"] == 2


def test_uv_empty_array_unresolved_latitude(radio_store: Store) -> None:
    make_array(radio_store)
    report = radio_uv.uv_coverage(
        radio_store, "array-1", declination_deg="0", frequency_mhz="1420.406"
    )
    assert report["ok"] is False
    assert report["latitude_milli_deg"] is None
    assert report["latitude_source"] == "unresolved"


def test_observation_blank_window_and_ghost_run(radio_store: Store) -> None:
    from astrovault.errors import NotFoundError

    seed_observation(radio_store)
    with raises_code(ValidationError, "blank_field", 2):
        make_observation(radio_store, "obs-9", starts_at=None)
    with raises_code(NotFoundError, "observing_run_not_found", 1):
        radio_observations.update_observation(
            radio_store, actor=ACTOR, code="obs-1", run_code="ghost-run"
        )
