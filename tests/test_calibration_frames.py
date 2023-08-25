import pytest

from astrovault.calibration_frames import (
    accept_calibration_frame,
    calibration_coverage,
    get_calibration_frame,
    list_calibration_frames,
    record_calibration_frame,
    reject_calibration_frame,
)
from astrovault.calibration_plans import set_calibration_plan_status
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR
from tests.test_calibration_plans import plan, seed_instrument
from tests.test_runs import book, seed_network


def checksum(number: int) -> str:
    return f"{number:064x}"


def frame(store: Store, number: int = 1, **overrides: object) -> dict:
    kwargs: dict[str, object] = {
        "actor": ACTOR,
        "plan_code": "flat-nightly",
        "captured_at": "2027-03-01T19:00:00Z",
        "file_path": f"cal/flat-{number}.fits",
        "checksum_sha256": checksum(number),
    }
    kwargs.update(overrides)
    return record_calibration_frame(store, **kwargs)  # type: ignore[arg-type]


def test_frame_record_accept_reject_lifecycle(store: Store) -> None:
    seed_instrument(store)
    plan(store)
    recorded = frame(store, checksum_sha256=checksum(1).upper())
    assert recorded["status"] == "captured"
    assert recorded["checksum_sha256"] == checksum(1)  # normalised lowercase
    accepted = accept_calibration_frame(
        store, actor=ACTOR, frame_id=int(recorded["id"]), quality_notes="clean"
    )
    assert accepted["status"] == "accepted" and accepted["quality_notes"] == "clean"
    # An accepted frame can still be rejected, but only with a reason.
    with pytest.raises(ValidationError) as caught:
        reject_calibration_frame(store, actor=ACTOR, frame_id=int(recorded["id"]), reason=" ")
    assert caught.value.code == "blank_field"
    rejected = reject_calibration_frame(
        store, actor=ACTOR, frame_id=int(recorded["id"]), reason="shutter shading"
    )
    assert rejected["status"] == "rejected"
    assert rejected["rejection_reason"] == "shutter shading"
    with pytest.raises(StateError) as caught:
        accept_calibration_frame(store, actor=ACTOR, frame_id=int(recorded["id"]))
    assert caught.value.code == "invalid_transition"
    second = frame(store, 2)
    reject_calibration_frame(store, actor=ACTOR, frame_id=int(second["id"]), reason="cloud")
    rows, total = list_calibration_frames(store, plan_code="flat-nightly", status="rejected")
    assert total == 2 and [row["id"] for row in rows] == [recorded["id"], second["id"]]
    assert get_calibration_frame(store, int(second["id"]))["file_path"] == "cal/flat-2.fits"
    with pytest.raises(NotFoundError) as caught:
        get_calibration_frame(store, 999)
    assert caught.value.code == "calibration_frame_not_found"


def test_frame_recording_rules(store: Store) -> None:
    seed_instrument(store)
    plan(store, valid_from="2027-03-01", valid_until="2027-03-31")
    frame(store, 1)
    with pytest.raises(ConflictError) as caught:  # same file twice under one plan
        frame(store, 1, file_path="cal/copy.fits")
    assert caught.value.code == "calibration_frame_exists"
    with pytest.raises(ConflictError) as caught:
        frame(store, 2, captured_at="2027-02-28T19:00:00Z")
    assert caught.value.code == "frame_outside_plan_validity"
    with pytest.raises(ConflictError) as caught:
        frame(store, 2, captured_at="2027-04-01T00:00:00Z")
    assert caught.value.code == "frame_outside_plan_validity"
    with pytest.raises(ValidationError) as caught:
        frame(store, 3, checksum_sha256="not-a-checksum")
    assert caught.value.code == "invalid_checksum"
    with pytest.raises(NotFoundError):
        frame(store, 3, plan_code="ghost-plan")
    set_calibration_plan_status(store, actor=ACTOR, code="flat-nightly", status="retired")
    with pytest.raises(ConflictError) as caught:
        frame(store, 4)
    assert caught.value.code == "calibration_plan_not_active"


def test_frame_run_instrument_must_match_plan(store: Store) -> None:
    allocation_id = seed_network(store)  # cam-1 mounted on tel-1
    book(store, allocation_id)  # run-1 with cam-1
    plan(store)
    recorded = frame(store, 1, run_code="run-1")
    assert recorded["run_code"] == "run-1"
    seed_instrument(store, "spec-1")
    plan(store, "arc-nightly", instrument_code="spec-1", kind="arc")
    with pytest.raises(ConflictError) as caught:
        frame(store, 2, plan_code="arc-nightly", run_code="run-1")
    assert caught.value.code == "frame_instrument_mismatch"
    with pytest.raises(NotFoundError):
        frame(store, 3, run_code="run-9")


def test_coverage_counts_accepted_and_flags_deficits(store: Store) -> None:
    seed_instrument(store)
    plan(store, required_count=3)  # flat-nightly
    plan(store, "bias-nightly", kind="bias", required_count=1, exposure_seconds="0.1")
    plan(store, "dark-weekly", kind="dark", cadence="weekly", required_count=2)
    for number in (1, 2):
        recorded = frame(store, number)
        accept_calibration_frame(store, actor=ACTOR, frame_id=int(recorded["id"]))
    frame(store, 3)  # captured only: does not count
    rejected = frame(store, 4)
    reject_calibration_frame(store, actor=ACTOR, frame_id=int(rejected["id"]), reason="cloud")
    outside = frame(store, 5, captured_at="2027-04-02T19:00:00Z")
    accept_calibration_frame(store, actor=ACTOR, frame_id=int(outside["id"]))
    bias = frame(store, 6, plan_code="bias-nightly")
    accept_calibration_frame(store, actor=ACTOR, frame_id=int(bias["id"]))

    report = calibration_coverage(store, from_date="2027-03-01", to_date="2027-03-31")
    by_plan = {row["plan_code"]: row for row in report["plans"]}  # type: ignore[union-attr]
    assert by_plan["flat-nightly"]["accepted_count"] == 2
    assert by_plan["flat-nightly"]["deficit"] == 1
    assert by_plan["flat-nightly"]["met"] is False
    assert by_plan["bias-nightly"]["met"] is True
    assert by_plan["dark-weekly"]["deficit"] == 2
    assert report["deficit_count"] == 2 and report["met_count"] == 1
    assert {row["plan_code"] for row in report["deficits"]} == {  # type: ignore[union-attr]
        "flat-nightly",
        "dark-weekly",
    }
    # Filters narrow the report; a met-only slice has no deficits.
    only_bias = calibration_coverage(
        store, from_date="2027-03-01", to_date="2027-03-31", kind="bias"
    )
    assert only_bias["deficit_count"] == 0
    # Retired plans drop out of coverage entirely.
    set_calibration_plan_status(store, actor=ACTOR, code="dark-weekly", status="retired")
    report = calibration_coverage(
        store, from_date="2027-03-01", to_date="2027-03-31", instrument_code="cam-1"
    )
    assert report["deficit_count"] == 1
    with pytest.raises(ValidationError) as caught:
        calibration_coverage(store, from_date="2027-03-31", to_date="2027-03-01")
    assert caught.value.code == "invalid_date_range"
    with pytest.raises(ValidationError) as caught:
        calibration_coverage(store, from_date="2020-01-01", to_date="2035-01-01")
    assert caught.value.code == "date_range_too_wide"
