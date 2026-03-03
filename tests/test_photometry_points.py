"""Photometry points: recording rules, quality flags, bulk ingest.

Hand-computed expectations: 12.500 mag stores as 12500
milli-magnitudes, a 0.020 uncertainty as 20, airmass 1.250 as
1250. The duplicate instant, the spectrograph, the retired
imager, and the exposure mismatch are each refused with their
own code, and bulk ingest follows the shared row-error contract
(rollback by default, partial with skip_invalid, dry-run counts
without writing).
"""

from __future__ import annotations

from pathlib import Path

from astrovault import photometry_ingest, photometry_points, targets
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code
from tests.photometry_seed import make_point
from tests.spectroscopy_seed import insert_exposure


def test_record_point_exact_units_and_enrichment(photometry_store: Store) -> None:
    row = make_point(photometry_store, airmass="1.250", notes="first")
    assert row["magnitude_milli"] == 12_500 and row["magnitude"] == "12.5"
    assert row["uncertainty_milli"] == 20 and row["uncertainty"] == "0.02"
    assert row["airmass_milli"] == 1_250 and row["airmass"] == "1.25"
    assert row["quality"] == "good" and row["exposure_id"] is None
    fetched = photometry_points.get_point(photometry_store, int(row["id"]))
    assert fetched["target_code"] == "var-1" and fetched["filter_name"] == "V"


def test_record_point_milli_spellings(photometry_store: Store) -> None:
    row = make_point(
        photometry_store,
        magnitude=None,
        magnitude_milli=-1_500,
        uncertainty=None,
        uncertainty_milli=5,
        airmass_milli=2_000,
    )
    assert row["magnitude"] == "-1.5" and row["airmass"] == "2"


def test_record_point_refusals(photometry_store: Store) -> None:
    store = photometry_store
    with raises_code(ValidationError, "ambiguous_quantity"):
        make_point(store, magnitude_milli=12_500)
    with raises_code(ValidationError, "fractional_milli"):
        make_point(store, magnitude="12.5005")
    with raises_code(ValidationError, "out_of_range"):
        make_point(store, uncertainty="0")
    with raises_code(ValidationError, "out_of_range"):
        make_point(store, airmass="0.500")
    with raises_code(ValidationError, "invalid_choice"):
        make_point(store, filter_name="H-alpha")
    with raises_code(ValidationError, "invalid_choice"):
        make_point(store, quality="fine")
    with raises_code(NotFoundError, "target_not_found"):
        make_point(store, target_code="nope-1")
    with raises_code(StateError, "instrument_not_photometry"):
        make_point(store, instrument_code="spec-1")
    with raises_code(StateError, "instrument_retired"):
        make_point(store, instrument_code="old-cam")
    # A photometer is admitted alongside imagers.
    assert make_point(store, instrument_code="phot-1")["instrument_code"] == "phot-1"


def test_duplicate_instant_conflicts(photometry_store: Store) -> None:
    make_point(photometry_store)
    with raises_code(ConflictError, "photometry_point_exists"):
        make_point(photometry_store, magnitude="12.600")
    # Another filter at the same instant is a different measurement.
    assert make_point(photometry_store, filter_name="B")["filter_name"] == "B"


def test_exposure_provenance_must_match(photometry_store: Store) -> None:
    targets.create_target(
        photometry_store,
        actor=ACTOR,
        code="hd1",
        name="HD 1",
        object_type="star",
        ra_deg=149.5,
        dec_deg=-29.0,
    )
    exposure_id = insert_exposure(photometry_store, instrument_code="cam-1")
    # The fixture exposure is hd1/cam-1/clear: target and filter differ.
    with raises_code(StateError, "exposure_mismatch"):
        make_point(photometry_store, exposure_id=exposure_id)
    with raises_code(NotFoundError, "exposure_not_found"):
        make_point(photometry_store, exposure_id=999_999)


def test_update_point_quality_and_notes(photometry_store: Store) -> None:
    row = make_point(photometry_store)
    updated = photometry_points.update_point(
        photometry_store, actor=ACTOR, point_id=int(row["id"]), quality="rejected", notes="cloud"
    )
    assert updated["quality"] == "rejected" and updated["notes"] == "cloud"
    assert updated["magnitude_milli"] == 12_500  # measurement never changes
    with raises_code(ValidationError, "no_changes"):
        photometry_points.update_point(photometry_store, actor=ACTOR, point_id=int(row["id"]))
    with raises_code(NotFoundError, "photometry_point_not_found"):
        photometry_points.get_point(photometry_store, 999_999)


def test_list_points_filters_and_parents(photometry_store: Store) -> None:
    make_point(photometry_store)
    make_point(photometry_store, observed_at="2027-03-01T02:00:00Z", filter_name="B")
    make_point(
        photometry_store,
        observed_at="2027-03-01T03:00:00Z",
        target_code="comp-1",
        quality="suspect",
    )
    rows, total = photometry_points.list_points(photometry_store, target_code="var-1")
    assert total == 2 and [row["filter_name"] for row in rows] == ["V", "B"]
    rows, total = photometry_points.list_points(photometry_store, quality="suspect")
    assert total == 1 and rows[0]["target_code"] == "comp-1"
    with raises_code(NotFoundError, "target_not_found"):
        photometry_points.list_points(photometry_store, target_code="nope-1")
    with raises_code(ValidationError, "invalid_choice"):
        photometry_points.list_points(photometry_store, filter_name="H-alpha")


def test_series_points_excludes_rejected(photometry_store: Store) -> None:
    make_point(photometry_store)
    make_point(photometry_store, observed_at="2027-03-01T02:00:00Z", quality="suspect")
    make_point(photometry_store, observed_at="2027-03-01T03:00:00Z", quality="rejected")
    good = photometry_points.series_points(photometry_store, "var-1", "V")
    assert len(good) == 1
    with_suspect = photometry_points.series_points(
        photometry_store, "var-1", "V", include_suspect=True
    )
    assert len(with_suspect) == 2


CSV_TEXT = (
    "target,observed_at,filter,magnitude,uncertainty,instrument,exposure_id,quality,airmass\n"
    "var-1,2027-03-01T01:00:00Z,V,12.500,0.020,cam-1,,good,1.250\n"
    "var-1,2027-03-01T02:00:00Z,V,12.600,0.020,cam-1,,,\n"
    "var-1,2027-03-01T03:00:00Z,V,not-a-mag,0.020,cam-1,,good,\n"
)


def test_ingest_csv_rollback_and_partial(photometry_store: Store, tmp_path: Path) -> None:
    path = tmp_path / "points.csv"
    path.write_text(CSV_TEXT)
    report = photometry_ingest.ingest_points(photometry_store, actor=ACTOR, path=str(path))
    assert report["total"] == 3 and report["applied"] == 0 and report["failed"] == 1
    assert report["would_apply"] == 2
    failures = report["failures"]
    assert isinstance(failures, list) and failures[0]["row"] == 3
    _rows, total = photometry_points.list_points(photometry_store)
    assert total == 0  # rolled back whole file
    partial = photometry_ingest.ingest_points(
        photometry_store, actor=ACTOR, path=str(path), skip_invalid=True
    )
    assert partial["applied"] == 2 and partial["failed"] == 1
    _rows, total = photometry_points.list_points(photometry_store)
    assert total == 2


def test_ingest_jsonl_dry_run_and_duplicates(photometry_store: Store, tmp_path: Path) -> None:
    path = tmp_path / "points.jsonl"
    path.write_text(
        '{"target": "var-1", "observed_at": "2027-03-01T01:00:00Z", "filter": "V",'
        ' "magnitude_milli": 12500, "uncertainty_milli": 20, "instrument": "cam-1"}\n'
        '{"target": "var-1", "observed_at": "2027-03-01T01:00:00Z", "filter": "V",'
        ' "magnitude_milli": 12600, "uncertainty_milli": 20, "instrument": "cam-1"}\n'
        "not json\n"
    )
    dry = photometry_ingest.ingest_points(
        photometry_store, actor=ACTOR, path=str(path), dry_run=True
    )
    assert dry["would_apply"] == 1 and dry["applied"] == 0 and dry["failed"] == 2
    codes = [failure["error"] for failure in dry["failures"]]  # type: ignore[index]
    assert codes == ["photometry_point_exists", "malformed_json_line"]
    _rows, total = photometry_points.list_points(photometry_store)
    assert total == 0


def test_ingest_envelope_refusals(photometry_store: Store, tmp_path: Path) -> None:
    bad = tmp_path / "bad.csv"
    bad.write_text("target,magnitude\nvar-1,12.5\n")
    with raises_code(ValidationError, "csv_header_mismatch"):
        photometry_ingest.ingest_points(photometry_store, actor=ACTOR, path=str(bad))
    odd = tmp_path / "points.txt"
    odd.write_text(CSV_TEXT)
    with raises_code(ValidationError, "invalid_format"):
        photometry_ingest.ingest_points(photometry_store, actor=ACTOR, path=str(odd))
