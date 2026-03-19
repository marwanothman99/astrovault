"""Photometry edge cases: exact medians, partial calibration, refusals.

The median of offsets 300 and 341 is exactly 641/2 milli, which
rounds half-even to 320 -- the tie case the exact-fraction
reporting exists to expose. A calibration night where the
comparison star was measured only with a suspect point must
answer partial, because suspect points never calibrate.
"""

from __future__ import annotations

from fractions import Fraction

from astrovault import (
    comp_stars,
    eclipse_events,
    lightcurve,
    photometry_points,
    standard_calibration,
    standard_stars,
)
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.exact_fit import fit_line
from astrovault.photometry_common import median_fraction, median_milli, percentile_milli
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code
from tests.photometry_seed import make_comp, make_point, make_standard

NIGHT = "2027-03-01"


def test_median_exact_tie_rounds_half_even() -> None:
    assert median_fraction([300, 341]) == Fraction(641, 2)
    assert median_milli([300, 341]) == 320
    assert median_milli([301, 342]) == 322
    assert median_fraction([7]) == Fraction(7)
    assert median_milli([9, 1, 5]) == 5


def test_percentile_nearest_rank() -> None:
    values = list(range(0, 1000, 50))
    assert percentile_milli(values, 5) == 0
    assert percentile_milli(values, 95) == 900
    assert percentile_milli([42], 95) == 42


def test_fit_line_exact_fraction() -> None:
    fit = fit_line([(1000, 350), (1500, 425), (2000, 500)])
    assert fit.slope == Fraction(3, 20)
    assert fit.intercept == Fraction(200)
    assert fit.ssr == Fraction(0)


def test_calibrate_suspect_comp_is_partial(photometry_store: Store) -> None:
    store = photometry_store
    make_comp(store)
    make_point(store, target_code="comp-1", magnitude="10.300", quality="suspect")
    make_point(store, observed_at="2027-03-01T02:00:00Z")
    report = comp_stars.calibrate(
        store, target_code="var-1", filter_name="V", instrument_code="cam-1", night=NIGHT
    )
    assert report["ok"] is False
    assert report["offset_milli"] is None
    records = report["records"]
    assert isinstance(records, list) and len(records) == 1
    assert records[0]["calibrated_milli"] is None
    assert records[0]["raw_milli"] == 12_500


def test_calibrate_no_comps_declared(photometry_store: Store) -> None:
    with raises_code(StateError, "no_comp_stars"):
        comp_stars.calibrate(
            photometry_store,
            target_code="var-1",
            filter_name="V",
            instrument_code="cam-1",
            night=NIGHT,
        )


def test_comp_star_is_target_refused(photometry_store: Store) -> None:
    with raises_code(ValidationError, "comp_star_is_target"):
        make_comp(photometry_store, "var-1")


def test_comp_duplicate_conflict(photometry_store: Store) -> None:
    make_comp(photometry_store)
    with raises_code(ConflictError, "comp_star_exists"):
        make_comp(photometry_store)


def test_comp_update_and_delete(photometry_store: Store) -> None:
    store = photometry_store
    row = make_comp(store)
    updated = comp_stars.update_comp_star(
        store, actor=ACTOR, comp_id=int(row["id"]), known_magnitude="10.250"
    )
    assert updated["known_magnitude_milli"] == 10_250
    assert updated["known_magnitude"] == "10.25"
    deleted = comp_stars.delete_comp_star(store, actor=ACTOR, comp_id=int(row["id"]))
    assert deleted["comp_target_code"] == "comp-1"
    _rows, total = comp_stars.list_comp_stars(store, target_code="var-1")
    assert total == 0


def test_point_update_quality_only(photometry_store: Store) -> None:
    store = photometry_store
    row = make_point(store)
    updated = photometry_points.update_point(
        store, actor=ACTOR, point_id=int(row["id"]), quality="rejected", notes="cloud"
    )
    assert updated["quality"] == "rejected"
    assert updated["magnitude_milli"] == 12_500
    with raises_code(ValidationError, "no_changes"):
        photometry_points.update_point(store, actor=ACTOR, point_id=int(row["id"]))


def test_point_missing_id(photometry_store: Store) -> None:
    with raises_code(NotFoundError, "photometry_point_not_found"):
        photometry_points.get_point(photometry_store, 9999)


def test_series_excludes_rejected_and_suspect(photometry_store: Store) -> None:
    store = photometry_store
    make_point(store)
    make_point(store, observed_at="2027-03-01T02:00:00Z", quality="suspect")
    make_point(store, observed_at="2027-03-01T03:00:00Z", quality="rejected")
    good = photometry_points.series_points(store, "var-1", "V")
    assert len(good) == 1
    with_suspect = photometry_points.series_points(store, "var-1", "V", include_suspect=True)
    assert len(with_suspect) == 2


def test_zero_point_partial_without_standards(photometry_store: Store) -> None:
    report = standard_calibration.zero_point(
        photometry_store, filter_name="V", instrument_code="cam-1", night=NIGHT
    )
    assert report["ok"] is False
    assert report["zero_point_milli"] is None
    assert report["standard_count"] == 0


def test_extinction_needs_three_points(photometry_store: Store) -> None:
    store = photometry_store
    make_standard(store)
    make_point(
        store,
        target_code="std-1",
        magnitude="9.350",
        airmass="1.000",
    )
    with raises_code(StateError, "insufficient_standard_observations"):
        standard_calibration.extinction_fit(
            store, filter_name="V", instrument_code="cam-1", night=NIGHT
        )


def test_candidate_standard_anchors_nothing(photometry_store: Store) -> None:
    store = photometry_store
    standard_stars.create_standard(
        store, actor=ACTOR, code="std-c", target_code="std-2", status="candidate"
    )
    standard_stars.add_magnitude(
        store, actor=ACTOR, standard_code="std-c", filter_name="V", magnitude="8.500"
    )
    make_point(store, target_code="std-2", magnitude="8.800")
    report = standard_calibration.zero_point(
        store, filter_name="V", instrument_code="cam-1", night=NIGHT
    )
    assert report["ok"] is False
    assert report["total"] == 0


def test_eclipse_duplicate_and_secondary(photometry_store: Store) -> None:
    store = photometry_store
    eclipse_events.record_eclipse(
        store,
        actor=ACTOR,
        target_code="var-1",
        observed_at="2027-03-01T00:00:00Z",
        depth="1.000",
        uncertainty_seconds=60,
    )
    with raises_code(ConflictError, "eclipse_event_exists"):
        eclipse_events.record_eclipse(
            store, actor=ACTOR, target_code="var-1", observed_at="2027-03-01T00:00:00Z"
        )
    secondary = eclipse_events.record_eclipse(
        store,
        actor=ACTOR,
        target_code="var-1",
        observed_at="2027-03-01T00:00:00Z",
        kind="secondary",
    )
    assert secondary["kind"] == "secondary"
    rows, total = eclipse_events.list_eclipses(store, target_code="var-1", kind="primary")
    assert total == 1 and rows[0]["depth_milli"] == 1000


def test_eclipse_oc_no_events(photometry_store: Store) -> None:
    with raises_code(StateError, "insufficient_observations"):
        eclipse_events.eclipse_oc(
            photometry_store,
            target_code="var-1",
            epoch_at="2027-03-01T00:00:00Z",
            period_days="2.5",
        )


def test_classify_insufficient_data(photometry_store: Store) -> None:
    make_point(photometry_store)
    report = lightcurve.classify(photometry_store, target_code="var-1", filter_name="V")
    assert report["classification"] == "insufficient-data"
    assert report["reasons"] == ["too_few_points"]
    assert report["top_peak"] is None


def test_magnitude_both_spellings_refused(photometry_store: Store) -> None:
    with raises_code(ValidationError, "ambiguous_quantity"):
        make_point(photometry_store, magnitude="12.500", magnitude_milli=12_500)


def test_uncertainty_must_be_positive(photometry_store: Store) -> None:
    with raises_code(ValidationError, "out_of_range"):
        make_point(photometry_store, uncertainty=None, uncertainty_milli=0)


def test_ingest_row_shape_refusals(photometry_store: Store, tmp_path: object) -> None:
    from pathlib import Path

    from astrovault import photometry_ingest

    rows = [
        '{"target": 7, "observed_at": "2027-03-01T01:00:00Z", "filter": "V",'
        ' "magnitude": "12.5", "uncertainty": "0.02", "instrument": "cam-1"}',
        '{"target": "var-1", "observed_at": "2027-03-01T01:00:00Z", "filter": "V",'
        ' "magnitude": 12.5, "uncertainty": "0.02", "instrument": "cam-1"}',
        '{"target": "var-1", "observed_at": "2027-03-01T01:00:00Z", "filter": "V",'
        ' "magnitude_milli": "12500", "uncertainty_milli": 20, "instrument": "cam-1"}',
        '{"target": "var-1", "observed_at": "2027-03-01T01:00:00Z", "filter": "V",'
        ' "magnitude": "12.5", "uncertainty": "0.02", "instrument": "cam-1",'
        ' "exposure_id": "x"}',
        '{"target": "var-1", "observed_at": "2027-03-01T01:00:00Z", "filter": "V",'
        ' "magnitude": "12.5", "uncertainty": "0.02", "instrument": "cam-1",'
        ' "quality": 3}',
        '{"target": "var-1", "observed_at": "2027-03-01T01:00:00Z", "filter": "V",'
        ' "magnitude": "12.5", "uncertainty": "0.02", "instrument": "cam-1",'
        ' "notes": 3}',
        '{"target": "var-1", "observed_at": "2027-03-01T01:00:00Z", "filter": "V",'
        ' "magnitude": "12.5", "uncertainty": "0.02", "instrument": "cam-1",'
        ' "exposure_id": "999"}',
    ]
    path = Path(str(tmp_path)) / "shapes.jsonl"
    path.write_text("\n".join(rows) + "\n")
    report = photometry_ingest.ingest_points(
        photometry_store, actor=ACTOR, path=str(path), skip_invalid=True
    )
    assert report["applied"] == 0 and report["failed"] == len(rows)
    failures = report["failures"]
    assert isinstance(failures, list)
    assert {failure["error"] for failure in failures} == {
        "ingest_row_shape",
        "exposure_not_found",
    }


def test_exposure_filter_mismatch(photometry_store: Store) -> None:
    from astrovault import targets
    from tests.spectroscopy_seed import insert_exposure

    store = photometry_store
    targets.create_target(
        store, actor=ACTOR, code="hd1", name="HD 1", object_type="star", ra_deg=149.5, dec_deg=-29.0
    )
    exposure_id = insert_exposure(store, instrument_code="cam-1")
    store.conn.execute(
        "UPDATE exposures SET target_code = 'var-1', filter_name = 'R' WHERE id = ?",
        (exposure_id,),
    )
    store.conn.commit()
    with raises_code(StateError, "exposure_mismatch"):
        make_point(store, exposure_id=exposure_id)
    store.conn.execute("UPDATE exposures SET filter_name = 'V' WHERE id = ?", (exposure_id,))
    store.conn.commit()
    matched = make_point(store, exposure_id=exposure_id)
    assert matched["exposure_id"] == exposure_id


def test_series_too_many_points(photometry_store: Store) -> None:
    store = photometry_store
    store.conn.executemany(
        "INSERT INTO photometry_points (target_code, observed_at, filter_name,"
        " magnitude_milli, uncertainty_milli, instrument_code, quality,"
        " created_at, updated_at) VALUES ('var-1', ?, 'V', 12000, 20, 'cam-1',"
        " 'good', '2027-03-01T00:00:00Z', '2027-03-01T00:00:00Z')",
        [
            (f"2027-03-{(index // 1440) + 1:02d}T{(index // 60) % 24:02d}:{index % 60:02d}:00Z",)
            for index in range(5001)
        ],
    )
    store.conn.commit()
    with raises_code(StateError, "too_many_points"):
        photometry_points.series_points(store, "var-1", "V")


def test_stetson_single_point_and_fit_predict() -> None:
    assert lightcurve.stetson_paired_index([12_000], [20]) == 0.0
    fit = fit_line([(0, 10), (2, 20)])
    assert fit.predict(1) == Fraction(15)
    assert fit.predict(4) == Fraction(30)


def test_classify_period_search_unavailable(photometry_store: Store) -> None:
    store = photometry_store
    for index in range(12):
        make_point(
            store,
            observed_at=f"2027-03-01T{index:02d}:00:00Z",
            magnitude=None,
            magnitude_milli=12_000 + (400 if index % 2 else -400),
        )
    report = lightcurve.classify(
        store,
        target_code="var-1",
        filter_name="V",
        min_period_days="10",
        max_period_days="0.5",
    )
    assert report["classification"] == "irregular"
    reasons = report["reasons"]
    assert isinstance(reasons, list) and reasons[0] == "variable"
    assert str(reasons[1]).startswith("period_search_unavailable:")


def test_phase_fold_no_points(photometry_store: Store) -> None:
    from astrovault import lightcurve_period

    with raises_code(StateError, "insufficient_observations"):
        lightcurve_period.phase_fold(
            photometry_store, target_code="var-1", filter_name="V", period_days="2.5"
        )


def test_notes_only_updates(photometry_store: Store) -> None:
    store = photometry_store
    comp = make_comp(store)
    updated = comp_stars.update_comp_star(
        store, actor=ACTOR, comp_id=int(comp["id"]), notes="rechecked"
    )
    assert updated["notes"] == "rechecked"
    assert updated["known_magnitude_milli"] == 10_000
    make_standard(store)
    rows, _total = standard_stars.list_magnitudes(store, standard_code="std-a")
    magnitude_id = int(rows[0]["id"])
    revised = standard_stars.update_magnitude(
        store, actor=ACTOR, magnitude_id=magnitude_id, uncertainty="0.010"
    )
    assert revised["uncertainty_milli"] == 10
    noted = standard_stars.update_magnitude(
        store, actor=ACTOR, magnitude_id=magnitude_id, notes="catalogue v2"
    )
    assert noted["notes"] == "catalogue v2"
