import pytest

from astrovault import errors
from astrovault.audit import list_audit
from astrovault.maintenance import set_maintenance_status
from astrovault.run_lifecycle import start_run
from astrovault.runs import get_run
from astrovault.store import Store
from astrovault.validation import format_datetime, utc_now
from tests.conftest import ACTOR
from tests.test_conditions import record
from tests.test_interlocks import engage
from tests.test_maintenance import make_window
from tests.test_runs import book, seed_network

RUN_DAY = "2027-03-01"


def test_run_creation_blocked_by_maintenance(store: Store) -> None:
    allocation_id = seed_network(store)
    make_window(store, "tel-work", starts_at=f"{RUN_DAY}T18:00:00Z", ends_at=f"{RUN_DAY}T21:00:00Z")
    with pytest.raises(errors.ConflictError) as caught:
        book(store, allocation_id)
    assert caught.value.code == "maintenance_blocks_scheduling"
    assert "tel-work" in caught.value.message
    # Cancelling the window frees the slot.
    set_maintenance_status(store, actor=ACTOR, code="tel-work", status="cancelled")
    assert book(store, allocation_id)["engaged_interlock_codes"] == []


def test_site_and_instrument_windows_block_creation(store: Store) -> None:
    allocation_id = seed_network(store)
    make_window(
        store,
        "site-work",
        scope_type="site",
        scope_code="cerro-alto",
        starts_at=f"{RUN_DAY}T22:00:00Z",
        ends_at="2027-03-02T02:00:00Z",
    )
    with pytest.raises(errors.ConflictError):
        book(store, allocation_id)
    set_maintenance_status(store, actor=ACTOR, code="site-work", status="cancelled")
    make_window(
        store,
        "cam-work",
        scope_type="instrument",
        scope_code="cam-1",
        starts_at=f"{RUN_DAY}T19:00:00Z",
        ends_at=f"{RUN_DAY}T20:00:00Z",
    )
    # Adjacent to the run start: allowed.
    assert book(store, allocation_id)["status"] == "scheduled"


def test_non_blocking_window_allows_creation(store: Store) -> None:
    allocation_id = seed_network(store)
    make_window(
        store,
        "quiet",
        starts_at=f"{RUN_DAY}T18:00:00Z",
        ends_at="2027-03-02T06:00:00Z",
        blocks_scheduling=False,
    )
    assert book(store, allocation_id)["status"] == "scheduled"


def test_interlock_flags_creation_and_refuses_start(store: Store) -> None:
    allocation_id = seed_network(store)
    engage(store)  # site wind-limit, engaged by ACTOR
    created = book(store, allocation_id)
    assert created["engaged_interlock_codes"] == ["wind-stop"]
    with pytest.raises(errors.ConflictError) as caught:
        start_run(store, actor=ACTOR, code="run-1")
    assert caught.value.code == "safety_interlock_engaged"
    assert get_run(store, "run-1")["status"] == "scheduled"
    from astrovault.interlocks import release_interlock

    release_interlock(store, actor="night-ops", code="wind-stop", reason="calm now")
    started = start_run(store, actor=ACTOR, code="run-1")
    assert started["status"] == "in_progress"
    # No readings: conditions unknown, warned in the response, not blocking.
    assert started["conditions"]["status"] == "unknown"


def test_window_created_after_booking_refuses_start(store: Store) -> None:
    allocation_id = seed_network(store)
    book(store, allocation_id)
    window = make_window(
        store, "late-work", starts_at=f"{RUN_DAY}T21:00:00Z", ends_at=f"{RUN_DAY}T22:00:00Z"
    )
    assert window["affected_run_codes"] == ["run-1"]
    with pytest.raises(errors.ConflictError) as caught:
        start_run(store, actor=ACTOR, code="run-1")
    assert caught.value.code == "maintenance_blocks_scheduling"
    set_maintenance_status(store, actor=ACTOR, code="late-work", status="cancelled")
    assert start_run(store, actor=ACTOR, code="run-1")["status"] == "in_progress"


def test_conditions_gate_start_and_override_is_audited(store: Store) -> None:
    allocation_id = seed_network(store)
    book(store, allocation_id)
    now = utc_now().replace(second=0, microsecond=0)
    record(store, recorded_at=format_datetime(now), wind_speed_ms="30")
    with pytest.raises(errors.ConflictError) as caught:
        start_run(store, actor=ACTOR, code="run-1")
    assert caught.value.code == "conditions_unsafe"
    with pytest.raises(errors.ValidationError):
        start_run(store, actor=ACTOR, code="run-1", override_conditions=" ")
    started = start_run(
        store,
        actor="night-ops",
        code="run-1",
        override_conditions="gusts easing, dome crew present",
    )
    assert started["conditions"]["status"] == "unsafe"
    entries, _total = list_audit(store, entity="run", entity_id="run-1")
    start_entry = next(e for e in entries if e["action"] == "run.in_progress")
    assert start_entry["actor"] == "night-ops"
    assert start_entry["detail"]["conditions_override_actor"] == "night-ops"
    assert start_entry["detail"]["conditions_override_reason"] == (
        "gusts easing, dome crew present"
    )
