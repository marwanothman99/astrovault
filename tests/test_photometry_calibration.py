"""Differential calibration, standard stars, zero-point, extinction.

Hand-computed: comparison offsets 300 and 340 milli-magnitudes
median to exactly 320, so a raw 12.500 calibrates to 12.180.
Standard offsets 320 and 300 median to 310. The extinction
points lie on offset = 200 + 150 * airmass exactly (350 at
airmass 1.0, 425 at 1.5, 500 at 2.0), so the fit must return
coefficient 150, zero-point 200, RMS 0.
"""

from __future__ import annotations

from astrovault import comp_stars, standard_calibration, standard_stars
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code
from tests.photometry_seed import make_point

NIGHT = "2027-03-01"


def _declare_comps(store: Store) -> None:
    comp_stars.add_comp_star(
        store,
        actor=ACTOR,
        target_code="var-1",
        comp_target_code="comp-1",
        filter_name="V",
        known_magnitude="10.000",
    )
    comp_stars.add_comp_star(
        store,
        actor=ACTOR,
        target_code="var-1",
        comp_target_code="comp-2",
        filter_name="V",
        known_magnitude_milli=11_000,
    )


def test_comp_star_crud(photometry_store: Store) -> None:
    store = photometry_store
    _declare_comps(store)
    rows, total = comp_stars.list_comp_stars(store, target_code="var-1")
    assert total == 2 and rows[0]["known_magnitude"] == "10"
    with raises_code(ConflictError, "comp_star_exists"):
        _declare_comps(store)
    with raises_code(ValidationError, "comp_star_is_target"):
        comp_stars.add_comp_star(
            store,
            actor=ACTOR,
            target_code="var-1",
            comp_target_code="var-1",
            filter_name="V",
            known_magnitude="10.000",
        )
    updated = comp_stars.update_comp_star(
        store, actor=ACTOR, comp_id=int(rows[0]["id"]), known_magnitude="10.050"
    )
    assert updated["known_magnitude_milli"] == 10_050
    deleted = comp_stars.delete_comp_star(store, actor=ACTOR, comp_id=int(rows[1]["id"]))
    assert deleted["comp_target_code"] == "comp-2"
    _rows, total = comp_stars.list_comp_stars(store)
    assert total == 1
    with raises_code(NotFoundError, "comp_star_not_found"):
        comp_stars.delete_comp_star(store, actor=ACTOR, comp_id=999_999)


def test_differential_calibration_exact(photometry_store: Store) -> None:
    store = photometry_store
    _declare_comps(store)
    make_point(store, target_code="comp-1", magnitude="10.300")
    make_point(store, target_code="comp-2", magnitude="11.340", observed_at="2027-03-01T01:05:00Z")
    make_point(store, magnitude="12.500", observed_at="2027-03-01T01:10:00Z")
    # A suspect comparison point must not move the offset.
    make_point(
        store,
        target_code="comp-1",
        magnitude="15.000",
        observed_at="2027-03-01T01:15:00Z",
        quality="suspect",
    )
    report = comp_stars.calibrate(
        store, target_code="var-1", filter_name="V", instrument_code="cam-1", night=NIGHT
    )
    assert report["ok"] is True
    assert report["offset_milli"] == 320 and report["offset_exact_milli"] == "320/1"
    records = report["records"]
    assert isinstance(records, list) and len(records) == 1
    assert records[0]["raw_milli"] == 12_500
    assert records[0]["calibrated_milli"] == 12_180
    assert len(report["comp_offsets"]) == 2  # type: ignore[arg-type]


def test_calibrate_partial_and_undeclared(photometry_store: Store) -> None:
    store = photometry_store
    with raises_code(StateError, "no_comp_stars"):
        comp_stars.calibrate(
            store, target_code="var-1", filter_name="V", instrument_code="cam-1", night=NIGHT
        )
    _declare_comps(store)
    make_point(store, magnitude="12.500")
    report = comp_stars.calibrate(
        store, target_code="var-1", filter_name="V", instrument_code="cam-1", night=NIGHT
    )
    assert report["ok"] is False and report["offset_milli"] is None
    records = report["records"]
    assert isinstance(records, list) and records[0]["calibrated_milli"] is None


def _declare_standards(store: Store) -> None:
    for code, target, catalogue in (("std-a", "std-1", "9.000"), ("std-b", "std-2", "10.000")):
        standard_stars.create_standard(
            store, actor=ACTOR, code=code, target_code=target, status="active"
        )
        standard_stars.add_magnitude(
            store, actor=ACTOR, standard_code=code, filter_name="V", magnitude=catalogue
        )


def test_standard_star_lifecycle_and_magnitudes(photometry_store: Store) -> None:
    store = photometry_store
    row = standard_stars.create_standard(store, actor=ACTOR, code="std-a", target_code="std-1")
    assert row["status"] == "candidate"
    with raises_code(StateError, "already_in_state"):
        standard_stars.set_standard_status(store, actor=ACTOR, code="std-a", status="candidate")
    standard_stars.set_standard_status(store, actor=ACTOR, code="std-a", status="active")
    standard_stars.set_standard_status(store, actor=ACTOR, code="std-a", status="retired")
    with raises_code(StateError, "invalid_transition"):
        standard_stars.set_standard_status(store, actor=ACTOR, code="std-a", status="active")
    magnitude = standard_stars.add_magnitude(
        store, actor=ACTOR, standard_code="std-a", filter_name="V", magnitude="9.000"
    )
    assert magnitude["magnitude_milli"] == 9_000
    with raises_code(ConflictError, "standard_magnitude_exists"):
        standard_stars.add_magnitude(
            store, actor=ACTOR, standard_code="std-a", filter_name="V", magnitude="9.100"
        )
    revised = standard_stars.update_magnitude(
        store, actor=ACTOR, magnitude_id=int(magnitude["id"]), magnitude="9.050"
    )
    assert revised["magnitude_milli"] == 9_050
    rows, total = standard_stars.list_magnitudes(store, standard_code="std-a")
    assert total == 1 and rows[0]["filter_name"] == "V"
    standard_stars.delete_magnitude(store, actor=ACTOR, magnitude_id=int(magnitude["id"]))
    _rows, total = standard_stars.list_magnitudes(store)
    assert total == 0
    listed, total = standard_stars.list_standards(store, target_code="std-1")
    assert total == 1 and listed[0]["code"] == "std-a"
    noted = standard_stars.update_standard(store, actor=ACTOR, code="std-a", notes="variable?")
    assert noted["notes"] == "variable?"


def test_zero_point_median_exact(photometry_store: Store) -> None:
    store = photometry_store
    _declare_standards(store)
    make_point(store, target_code="std-1", magnitude="9.320")
    make_point(store, target_code="std-2", magnitude="10.300", observed_at="2027-03-01T02:00:00Z")
    report = standard_calibration.zero_point(
        store, filter_name="V", instrument_code="cam-1", night=NIGHT
    )
    assert report["ok"] is True and report["zero_point_milli"] == 310
    assert report["standard_count"] == 2 and report["total"] == 2
    empty = standard_calibration.zero_point(
        store, filter_name="B", instrument_code="cam-1", night=NIGHT
    )
    assert empty["ok"] is False and empty["zero_point_milli"] is None


def test_extinction_fit_known_line(photometry_store: Store) -> None:
    store = photometry_store
    _declare_standards(store)
    # offset = 200 + 150 * airmass over catalogue 9.000 / 10.000.
    make_point(store, target_code="std-1", magnitude="9.350", airmass="1.000")
    make_point(
        store,
        target_code="std-2",
        magnitude="10.425",
        airmass="1.500",
        observed_at="2027-03-01T02:00:00Z",
    )
    make_point(
        store,
        target_code="std-1",
        magnitude="9.500",
        airmass="2.000",
        observed_at="2027-03-01T03:00:00Z",
    )
    make_point(store, target_code="std-2", magnitude="10.400", observed_at="2027-03-01T04:00:00Z")
    report = standard_calibration.extinction_fit(
        store, filter_name="V", instrument_code="cam-1", night=NIGHT
    )
    assert report["extinction_milli_per_airmass"] == 150
    assert report["extinction_exact"] == "150/1"
    assert report["zero_point_milli"] == 200 and report["rms_milli"] == 0
    assert report["observation_count"] == 3 and report["without_airmass_count"] == 1


def test_extinction_fit_insufficient(photometry_store: Store) -> None:
    store = photometry_store
    _declare_standards(store)
    make_point(store, target_code="std-1", magnitude="9.350", airmass="1.000")
    with raises_code(StateError, "insufficient_standard_observations"):
        standard_calibration.extinction_fit(
            store, filter_name="V", instrument_code="cam-1", night=NIGHT
        )
