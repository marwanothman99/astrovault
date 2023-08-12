import pytest

from astrovault.allocations import award_allocation, decline_allocation
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.instruments import create_instrument, mount_instrument, unmount_instrument
from astrovault.people import set_investigator_status
from astrovault.run_lifecycle import (
    cancel_run,
    complete_run,
    start_run,
    weather_lost_run,
)
from astrovault.runs import create_run, get_run, list_runs
from astrovault.store import Store
from astrovault.telescopes import create_telescope, set_telescope_status
from tests.conftest import ACTOR
from tests.test_reviews_allocations import accepted_proposal

NIGHT = "2027-03-01"


def seed_allocation(store: Store, *, hours: str = "10", telescope: str = "tel-1") -> int:
    award = award_allocation(
        store,
        actor=ACTOR,
        proposal_code="prop-1",
        telescope_code=telescope,
        allocated_hours=hours,
    )
    return int(award["id"])


def seed_network(store: Store, *, hours: str = "10") -> int:
    """Accepted proposal, tel-1 with cam-1 mounted, one awarded allocation."""
    accepted_proposal(store)
    create_instrument(store, actor=ACTOR, code="cam-1", name="Camera", kind="imager")
    mount_instrument(store, actor=ACTOR, code="cam-1", telescope_code="tel-1")
    return seed_allocation(store, hours=hours)


def seed_second_telescope(store: Store) -> int:
    create_telescope(
        store,
        actor=ACTOR,
        code="tel-2",
        site_code="cerro-alto",
        name="Second",
        aperture_m=1.0,
        focal_ratio=10.0,
        mount_type="fork",
    )
    return seed_allocation(store, telescope="tel-2")


def book(store: Store, allocation_id: int, code: str = "run-1", **overrides: object) -> dict:
    kwargs: dict[str, object] = {
        "actor": ACTOR,
        "code": code,
        "allocation_id": allocation_id,
        "telescope_code": "tel-1",
        "instrument_code": "cam-1",
        "observer_code": "pi-1",
        "starts_at": f"{NIGHT}T20:00:00Z",
        "ends_at": f"{NIGHT}T23:00:00Z",
    }
    kwargs.update(overrides)
    return create_run(store, **kwargs)  # type: ignore[arg-type]


def book_second(store: Store, allocation_id: int, **overrides: object) -> dict:
    """A second run on tel-1 without the instrument, observed by co-1."""
    defaults: dict[str, object] = {
        "code": "run-2",
        "instrument_code": None,
        "observer_code": "co-1",
    }
    defaults.update(overrides)
    return book(store, allocation_id, **defaults)


def test_run_creation_and_listing(store: Store) -> None:
    allocation_id = seed_network(store)
    run = book(store, allocation_id)
    assert run["status"] == "scheduled"
    assert run["duration_minutes"] == 180
    assert run["target_count"] == 0
    assert run["estimated_cost_cents"] == 0  # tel-1 has no hourly rate
    assert get_run(store, "run-1")["code"] == "run-1"
    rows, total = list_runs(store, telescope_code="tel-1", status="scheduled")
    assert total == 1 and rows[0]["code"] == "run-1"
    rows, total = list_runs(store, observer_code="co-1")
    assert total == 0 and rows == []
    with pytest.raises(NotFoundError) as caught:
        get_run(store, "nowhere")
    assert caught.value.code == "run_not_found"
    with pytest.raises(ConflictError) as caught:
        book(store, allocation_id, starts_at=f"{NIGHT}T23:00:00Z", ends_at="2027-03-02T01:00:00Z")
    assert caught.value.code == "run_exists"


def test_overlap_matrix(store: Store) -> None:
    allocation_id = seed_network(store)
    allocation_two = seed_second_telescope(store)
    book(store, allocation_id)
    overlap = {"starts_at": f"{NIGHT}T22:00:00Z", "ends_at": "2027-03-02T01:00:00Z"}
    cases = [
        # Same instrument (hence same telescope): instrument reported first.
        ({"allocation_id": allocation_id}, "instrument_overlap"),
        # Same telescope, no instrument, different observer.
        (
            {"allocation_id": allocation_id, "instrument_code": None, "observer_code": "co-1"},
            "telescope_overlap",
        ),
        # Different telescope and allocation, same observer.
        (
            {"allocation_id": allocation_two, "telescope_code": "tel-2", "instrument_code": None},
            "observer_overlap",
        ),
    ]
    for index, (overrides, code) in enumerate(cases):
        merged = {**overlap, **overrides}
        clash_allocation = int(merged.pop("allocation_id"))
        with pytest.raises(ConflictError) as caught:
            book(store, clash_allocation, code=f"clash-{index}", **merged)
        assert caught.value.code == code
        assert "run-1" in caught.value.message  # names the clashing run
    # Adjacency (end == start) is not an overlap.
    adjacent = book(
        store,
        allocation_id,
        code="run-2",
        starts_at=f"{NIGHT}T23:00:00Z",
        ends_at="2027-03-02T01:00:00Z",
    )
    assert adjacent["duration_minutes"] == 120


def test_allocation_accounting_at_booking(store: Store) -> None:
    allocation_id = seed_network(store, hours="2")  # 120 allocated minutes
    book(store, allocation_id, ends_at=f"{NIGHT}T21:30:00Z")  # 90 minutes
    with pytest.raises(ConflictError) as caught:  # 90 + 60 > 120
        book_second(
            store,
            allocation_id,
            starts_at=f"{NIGHT}T22:00:00Z",
            ends_at=f"{NIGHT}T23:00:00Z",
        )
    assert caught.value.code == "allocation_time_exceeded"
    exact = book(
        store,
        allocation_id,
        code="run-3",
        instrument_code=None,
        observer_code="co-1",
        starts_at=f"{NIGHT}T22:00:00Z",
        ends_at=f"{NIGHT}T22:30:00Z",
    )  # exactly the remaining 30
    assert exact["duration_minutes"] == 30


def test_run_creation_rules(store: Store) -> None:
    allocation_id = seed_network(store)
    allocation_two = seed_second_telescope(store)
    with pytest.raises(ConflictError) as caught:  # allocation is for tel-2
        book(store, allocation_two)
    assert caught.value.code == "allocation_telescope_mismatch"
    create_instrument(store, actor=ACTOR, code="cam-2", name="Spare", kind="imager")
    with pytest.raises(ConflictError) as caught:  # cam-2 is not mounted anywhere
        book(store, allocation_id, instrument_code="cam-2")
    assert caught.value.code == "instrument_not_mounted"
    set_investigator_status(store, actor=ACTOR, code="co-1", status="suspended")
    with pytest.raises(ConflictError) as caught:
        book(store, allocation_id, observer_code="co-1")
    assert caught.value.code == "observer_not_active"
    decline_allocation(store, actor=ACTOR, allocation_id=allocation_id)
    with pytest.raises(StateError) as caught:
        book(store, allocation_id)
    assert caught.value.code == "allocation_not_awarded"
    with pytest.raises(NotFoundError) as caught:
        book(store, 9999)
    assert caught.value.code == "allocation_not_found"


def test_run_window_validation(store: Store) -> None:
    allocation_id = seed_network(store, hours="40")
    cases = [
        ({"ends_at": f"{NIGHT}T20:00:00Z"}, "invalid_time_window"),
        (
            {"starts_at": f"{NIGHT}T23:00:00Z", "ends_at": f"{NIGHT}T20:00:00Z"},
            "invalid_time_window",
        ),
        ({"ends_at": "2027-03-02T20:01:00Z"}, "run_too_long"),
        ({"starts_at": f"{NIGHT}T20:00:30Z"}, "datetime_not_minute_aligned"),
        ({"starts_at": "not-a-time"}, "invalid_datetime"),
    ]
    for index, (overrides, code) in enumerate(cases):
        with pytest.raises(ValidationError) as caught:
            book(store, allocation_id, code=f"bad-{index}", **overrides)
        assert caught.value.code == code
    # A full 24 hours is allowed; offsets are normalised to UTC.
    run = book(
        store,
        allocation_id,
        code="run-long",
        starts_at=f"{NIGHT}T22:00:00+02:00",
        ends_at="2027-03-02T20:00:00Z",
    )
    assert run["starts_at"] == f"{NIGHT}T20:00:00Z"
    assert run["duration_minutes"] == 1440


def test_run_lifecycle(store: Store) -> None:
    allocation_id = seed_network(store)
    book(store, allocation_id)
    with pytest.raises(StateError) as caught:  # cannot complete before starting
        complete_run(store, actor=ACTOR, code="run-1")
    assert caught.value.code == "invalid_transition"
    assert start_run(store, actor=ACTOR, code="run-1")["status"] == "in_progress"
    with pytest.raises(StateError):  # already started
        start_run(store, actor=ACTOR, code="run-1")
    completed = complete_run(store, actor=ACTOR, code="run-1", actual_minutes=150)
    assert completed["status"] == "completed"
    assert completed["actual_minutes"] == 150
    for action in (start_run, cancel_run, weather_lost_run):
        with pytest.raises(StateError):  # completed is terminal
            action(store, actor=ACTOR, code="run-1")


def test_actual_minutes_tolerance_and_accounting(store: Store) -> None:
    allocation_id = seed_network(store, hours="2")  # 120 allocated minutes
    book(store, allocation_id, ends_at=f"{NIGHT}T22:00:00Z")  # 120-minute run
    start_run(store, actor=ACTOR, code="run-1")
    with pytest.raises(ValidationError) as caught:  # beyond window + 60 tolerance
        complete_run(store, actor=ACTOR, code="run-1", actual_minutes=181)
    assert caught.value.code == "out_of_range"
    with pytest.raises(ConflictError) as caught:  # within tolerance, over allocation
        complete_run(store, actor=ACTOR, code="run-1", actual_minutes=150)
    assert caught.value.code == "allocation_time_exceeded"
    complete_run(store, actor=ACTOR, code="run-1", actual_minutes=60)
    # Actual time consumed 60 of 120, so another 60 fits.
    book_second(
        store,
        allocation_id,
        starts_at="2027-03-02T20:00:00Z",
        ends_at="2027-03-02T21:00:00Z",
    )


def test_cancel_and_weather_accounting(store: Store) -> None:
    allocation_id = seed_network(store, hours="2")
    book(store, allocation_id, ends_at=f"{NIGHT}T22:00:00Z")  # all 120 minutes
    weather_lost_run(store, actor=ACTOR, code="run-1")
    # Weather frees allocation time but the slot stays blocked.
    with pytest.raises(ConflictError) as caught:
        book_second(
            store,
            allocation_id,
            ends_at=f"{NIGHT}T21:00:00Z",
        )
    assert caught.value.code == "telescope_overlap"
    book(
        store,
        allocation_id,
        code="run-3",
        starts_at="2027-03-02T20:00:00Z",
        ends_at="2027-03-02T22:00:00Z",
    )
    # Cancelling frees both the slot and the time: rebook identically.
    cancel_run(store, actor=ACTOR, code="run-3")
    rebooked = book(
        store,
        allocation_id,
        code="run-4",
        starts_at="2027-03-02T20:00:00Z",
        ends_at="2027-03-02T22:00:00Z",
    )
    assert rebooked["status"] == "scheduled"


def test_run_on_decommissioned_telescope_and_list_filters(store: Store) -> None:
    allocation_id = seed_network(store)
    book(store, allocation_id, notes="transit night")
    rows, total = list_runs(store, allocation_id=allocation_id, search="transit")
    assert total == 1 and rows[0]["code"] == "run-1"
    unmount_instrument(store, actor=ACTOR, code="cam-1")
    set_telescope_status(store, actor=ACTOR, code="tel-1", status="decommissioned")
    with pytest.raises(ConflictError) as caught:
        book_second(
            store,
            allocation_id,
            starts_at="2027-03-02T20:00:00Z",
            ends_at="2027-03-02T21:00:00Z",
        )
    assert caught.value.code == "telescope_decommissioned"
