import pytest

from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.exposures import (
    capture_exposure,
    create_exposure,
    fail_exposure,
    get_exposure,
    list_exposures,
)
from astrovault.instruments import create_instrument
from astrovault.run_lifecycle import cancel_run, complete_run, start_run
from astrovault.run_targets import add_run_target
from astrovault.store import Store
from tests.conftest import ACTOR
from tests.test_runs import NIGHT, book, seed_network
from tests.test_targets import seed_target


def seed_run_with_target(store: Store) -> None:
    """run-1 20:00-23:00 on cam-1 with m31 planned."""
    allocation_id = seed_network(store)
    seed_target(store, "m31")
    seed_target(store, "m42", name="Orion Nebula", object_type="nebula")
    book(store, allocation_id)
    add_run_target(
        store, actor=ACTOR, run_code="run-1", target_code="m31", sequence=1, planned_minutes=90
    )


def exposure(store: Store, **overrides: object) -> dict:
    kwargs: dict[str, object] = {
        "actor": ACTOR,
        "run_code": "run-1",
        "target_code": "m31",
        "instrument_code": "cam-1",
        "started_at": f"{NIGHT}T20:05:00Z",
        "duration_seconds": 600,
        "filter_name": "V",
    }
    kwargs.update(overrides)
    return create_exposure(store, **kwargs)  # type: ignore[arg-type]


def test_exposure_creation_exact_conditions_and_listing(store: Store) -> None:
    seed_run_with_target(store)
    created = exposure(store, seeing_arcsec="1.25", airmass="1.4", readout_mode="binned-2x2")
    assert created["status"] == "planned"
    assert created["ends_at"] == f"{NIGHT}T20:15:00Z"
    assert created["seeing_milli_arcsec"] == 1250 and created["seeing_arcsec"] == "1.25"
    assert created["airmass_milli"] == 1400 and created["airmass"] == "1.4"
    assert get_exposure(store, int(created["id"]))["filter_name"] == "V"
    rows, total = list_exposures(store, run_code="run-1", target_code="m31", status="planned")
    assert total == 1 and rows[0]["id"] == created["id"]
    rows, total = list_exposures(store, instrument_code="cam-1", status="captured")
    assert total == 0 and rows == []
    with pytest.raises(NotFoundError) as caught:
        get_exposure(store, 999)
    assert caught.value.code == "exposure_not_found"


def test_exposure_window_strictly_inside_run(store: Store) -> None:
    seed_run_with_target(store)
    # Ending exactly at run end and starting exactly at run start are inside.
    edge = exposure(store, started_at=f"{NIGHT}T22:50:00Z", duration_seconds=600)
    assert edge["ends_at"] == f"{NIGHT}T23:00:00Z"
    for overrides in (
        {"started_at": f"{NIGHT}T19:59:00Z"},
        {"started_at": f"{NIGHT}T22:51:00Z", "duration_seconds": 600},  # ends 23:01
        {"started_at": f"{NIGHT}T23:00:00Z", "duration_seconds": 1},
    ):
        with pytest.raises(ConflictError) as caught:
            exposure(store, **overrides)
        assert caught.value.code == "exposure_outside_run_window", overrides


def test_exposure_plan_instrument_and_overlap_rules(store: Store) -> None:
    seed_run_with_target(store)
    create_instrument(store, actor=ACTOR, code="spec-1", name="Spectrograph", kind="spectrograph")
    with pytest.raises(ConflictError) as caught:  # m42 exists but is not planned
        exposure(store, target_code="m42")
    assert caught.value.code == "target_not_planned"
    with pytest.raises(ConflictError) as caught:
        exposure(store, instrument_code="spec-1")
    assert caught.value.code == "exposure_instrument_mismatch"
    with pytest.raises(NotFoundError):
        exposure(store, target_code="ghost")
    first = exposure(store)
    with pytest.raises(ConflictError) as caught:  # same instrument, overlapping
        exposure(store, started_at=f"{NIGHT}T20:10:00Z")
    assert caught.value.code == "exposure_overlap"
    adjacent = exposure(store, started_at=f"{NIGHT}T20:15:00Z")  # adjacency is fine
    assert adjacent["id"] != first["id"]
    # A failed exposure frees its slot.
    start_run(store, actor=ACTOR, code="run-1")
    fail_exposure(store, actor=ACTOR, exposure_id=int(first["id"]), reason="shutter fault")
    replacement = exposure(store, started_at=f"{NIGHT}T20:05:00Z", duration_seconds=300)
    assert replacement["status"] == "planned"


def test_exposure_validation(store: Store) -> None:
    seed_run_with_target(store)
    cases = [
        ({"duration_seconds": 0}, "out_of_range"),
        ({"duration_seconds": True}, "invalid_integer"),
        ({"filter_name": "orange"}, "invalid_choice"),
        ({"filter_name": "h-alpha"}, "invalid_choice"),  # vocabulary is case-exact
        ({"readout_mode": "turbo"}, "invalid_choice"),
        ({"seeing_arcsec": "0"}, "out_of_range"),
        ({"seeing_arcsec": "61"}, "out_of_range"),
        ({"seeing_arcsec": "1.0001"}, "fractional_milli"),
        ({"airmass": "0.9"}, "out_of_range"),
        ({"airmass": "10.5"}, "out_of_range"),
    ]
    for overrides, code in cases:
        with pytest.raises(ValidationError) as caught:
            exposure(store, **overrides)
        assert caught.value.code == code, overrides
    assert exposure(store, filter_name="H-alpha", airmass="1")["airmass"] == "1"


def test_exposure_capture_requires_run_in_progress(store: Store) -> None:
    seed_run_with_target(store)
    created = exposure(store)
    with pytest.raises(StateError) as caught:  # run still scheduled
        capture_exposure(store, actor=ACTOR, exposure_id=int(created["id"]))
    assert caught.value.code == "run_not_in_progress"
    start_run(store, actor=ACTOR, code="run-1")
    captured = capture_exposure(
        store, actor=ACTOR, exposure_id=int(created["id"]), seeing_arcsec="0.8"
    )
    assert captured["status"] == "captured" and captured["seeing_arcsec"] == "0.8"
    with pytest.raises(StateError) as caught:
        fail_exposure(store, actor=ACTOR, exposure_id=int(created["id"]))
    assert caught.value.code == "invalid_transition"
    second = exposure(store, started_at=f"{NIGHT}T21:00:00Z")
    complete_run(store, actor=ACTOR, code="run-1", actual_minutes=170)
    # Marking after completion is allowed (late bookkeeping).
    assert capture_exposure(store, actor=ACTOR, exposure_id=int(second["id"]))["status"] == (
        "captured"
    )


def test_exposure_on_cancelled_run_refused(store: Store) -> None:
    seed_run_with_target(store)
    cancel_run(store, actor=ACTOR, code="run-1")
    with pytest.raises(StateError) as caught:
        exposure(store)
    assert caught.value.code == "run_not_active"
