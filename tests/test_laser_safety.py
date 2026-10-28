"""Laser safety: shutters, avoidance, segregated approval, gating.

The gating matrix isolates each blocker -- shutter closed, avoidance
window, engaged interlock, unsafe conditions, laser or AO system
not operational -- and the check report states them together. The
happy path opens the shutter, requests, approves as a second actor,
and propagates 90 minutes into the log.
"""

from __future__ import annotations

from astrovault import (
    ao_systems,
    guide_stars,
    interlocks,
    laser_gate,
    laser_propagation,
    laser_safety,
)
from astrovault.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    StateError,
    ValidationError,
)
from astrovault.safety_common import AssetScope
from astrovault.store import Store
from tests.conftest import ACTOR, factory, make_reading, raises_code
from tests.test_guide_stars import seed_guide_stars

WINDOW = {"starts_at": "2027-03-01T21:00:00Z", "ends_at": "2027-03-01T22:30:00Z"}

make_propagation = factory(
    laser_propagation.create_propagation,
    {"guide_star_code": "lgs-1", **WINDOW},
)


def _open_shutter(store: Store) -> None:
    laser_safety.record_shutter_event(
        store,
        actor=ACTOR,
        guide_star_code="lgs-1",
        event="opened",
        at="2027-03-01T20:55:00Z",
        reason="night start",
    )


def _approved(store: Store) -> int:
    session = make_propagation(store)
    laser_propagation.approve_propagation(
        store, actor="safety-officer", propagation_id=int(session["id"])
    )
    return int(session["id"])


def test_shutter_events_alternate_and_order(store: Store) -> None:
    seed_guide_stars(store)
    assert laser_safety.shutter_state(store, "lgs-1") == "closed"
    with raises_code(StateError, "laser_shutter_already_closed", 1):
        laser_safety.record_shutter_event(
            store,
            actor=ACTOR,
            guide_star_code="lgs-1",
            event="closed",
            at="2027-03-01T20:50:00Z",
        )
    row = laser_safety.record_shutter_event(
        store,
        actor=ACTOR,
        guide_star_code="lgs-1",
        event="opened",
        at="2027-03-01T20:55:00Z",
    )
    assert row["shutter_state"] == "open"
    with raises_code(StateError, "laser_shutter_already_open", 1):
        laser_safety.record_shutter_event(
            store,
            actor=ACTOR,
            guide_star_code="lgs-1",
            event="opened",
            at="2027-03-01T20:56:00Z",
        )
    with raises_code(ConflictError, "laser_shutter_out_of_order", 1):
        laser_safety.record_shutter_event(
            store,
            actor=ACTOR,
            guide_star_code="lgs-1",
            event="closed",
            at="2027-03-01T20:54:00Z",
        )
    laser_safety.record_shutter_event(
        store,
        actor=ACTOR,
        guide_star_code="lgs-1",
        event="closed",
        at="2027-03-01T23:00:00Z",
        reason="night end",
    )
    assert laser_safety.shutter_state(store, "lgs-1") == "closed"
    rows, total = laser_safety.list_shutter_events(store, guide_star_code="lgs-1")
    assert total == 2 and rows[0]["event"] == "closed"
    with raises_code(StateError, "guide_star_not_laser", 1):
        laser_safety.record_shutter_event(
            store, actor=ACTOR, guide_star_code="ngs-1", event="opened"
        )
    with raises_code(ValidationError, "invalid_choice", 2):
        laser_safety.record_shutter_event(store, actor=ACTOR, guide_star_code="lgs-1", event="ajar")


def test_avoidance_window_lifecycle(store: Store) -> None:
    seed_guide_stars(store)
    row = laser_safety.create_avoidance_window(
        store,
        actor=ACTOR,
        site_code="cerro-alto",
        starts_at="2027-03-01T21:30:00Z",
        ends_at="2027-03-01T22:00:00Z",
        reason="scheduled overflight",
    )
    assert row["status"] == "active" and row["minutes"] == 30
    fetched = laser_safety.get_avoidance_window(store, int(row["id"]))
    assert fetched["reason"] == "scheduled overflight"
    rows, total = laser_safety.list_avoidance_windows(store, site_code="cerro-alto")
    assert total == 1
    cancelled = laser_safety.cancel_avoidance_window(store, actor=ACTOR, window_id=int(row["id"]))
    assert cancelled["status"] == "cancelled"
    with raises_code(StateError, "aircraft_avoidance_not_active", 1):
        laser_safety.cancel_avoidance_window(store, actor=ACTOR, window_id=int(row["id"]))
    with raises_code(NotFoundError, "site_not_found", 1):
        laser_safety.create_avoidance_window(
            store,
            actor=ACTOR,
            site_code="ghost",
            starts_at="2027-03-01T21:30:00Z",
            ends_at="2027-03-01T22:00:00Z",
            reason="overflight",
        )
    with raises_code(NotFoundError, "aircraft_avoidance_window_not_found", 1):
        laser_safety.get_avoidance_window(store, 999)


def test_propagation_happy_path_and_log(store: Store) -> None:
    seed_guide_stars(store)
    _open_shutter(store)
    check = laser_gate.check_propagation(store, guide_star_code="lgs-1", **WINDOW)
    assert check["ok"] is True and check["minutes"] == 90
    assert check["conditions_status"] == "unknown"
    session_id = _approved(store)
    row = laser_propagation.propagate(store, actor=ACTOR, propagation_id=session_id)
    assert row["status"] == "completed" and row["minutes"] == 90
    assert row["propagation_minutes_total"] == 90
    assert row["approved_by"] == "safety-officer" and row["requested_by"] == ACTOR
    log = laser_propagation.propagation_log(store)
    assert log["total_minutes"] == 90 and log["total_sessions"] == 1
    lasers = log["lasers"]
    assert isinstance(lasers, list) and lasers[0]["site_code"] == "cerro-alto"
    detail = guide_stars.guide_star_detail(store, "lgs-1")
    assert detail["propagation_minutes"] == 90 and detail["shutter_state"] == "open"
    rows, total = laser_propagation.list_propagations(store, status="completed")
    assert total == 1
    assert laser_propagation.get_propagation(store, session_id)["status"] == "completed"


def test_propagation_approval_segregation_and_states(store: Store) -> None:
    seed_guide_stars(store)
    session = make_propagation(store)
    session_id = int(session["id"])
    with raises_code(PermissionDeniedError, "laser_approval_segregation", 1):
        laser_propagation.approve_propagation(store, actor=ACTOR, propagation_id=session_id)
    with raises_code(StateError, "laser_propagation_not_approved", 1):
        laser_propagation.propagate(store, actor=ACTOR, propagation_id=session_id)
    laser_propagation.approve_propagation(store, actor="safety-officer", propagation_id=session_id)
    with raises_code(StateError, "laser_propagation_not_planned", 1):
        laser_propagation.approve_propagation(
            store, actor="safety-officer", propagation_id=session_id
        )
    cancelled = laser_propagation.cancel_propagation(store, actor=ACTOR, propagation_id=session_id)
    assert cancelled["status"] == "cancelled"
    with raises_code(StateError, "laser_propagation_not_cancellable", 1):
        laser_propagation.cancel_propagation(store, actor=ACTOR, propagation_id=session_id)
    with raises_code(NotFoundError, "laser_propagation_not_found", 1):
        laser_propagation.get_propagation(store, 999)


def test_propagation_overlap_refused(store: Store) -> None:
    seed_guide_stars(store)
    make_propagation(store)
    with raises_code(ConflictError, "laser_propagation_overlap", 1):
        make_propagation(store, starts_at="2027-03-01T22:00:00Z", ends_at="2027-03-01T23:00:00Z")
    adjacent = make_propagation(
        store, starts_at="2027-03-01T22:30:00Z", ends_at="2027-03-01T23:30:00Z"
    )
    assert adjacent["status"] == "planned"


def _blocker_codes(store: Store) -> list[str]:
    report = laser_gate.check_propagation(store, guide_star_code="lgs-1", **WINDOW)
    blockers = report["blockers"]
    assert isinstance(blockers, list)
    return [str(blocker["code"]) for blocker in blockers]


def test_gating_shutter_and_avoidance(store: Store) -> None:
    seed_guide_stars(store)
    assert _blocker_codes(store) == ["laser_shutter_closed"]
    session_id = _approved(store)
    with raises_code(ConflictError, "laser_shutter_closed", 1):
        laser_propagation.propagate(store, actor=ACTOR, propagation_id=session_id)
    _open_shutter(store)
    laser_safety.create_avoidance_window(
        store,
        actor=ACTOR,
        site_code="cerro-alto",
        starts_at="2027-03-01T21:30:00Z",
        ends_at="2027-03-01T22:00:00Z",
        reason="scheduled overflight",
    )
    assert _blocker_codes(store) == ["aircraft_avoidance_active"]
    with raises_code(ConflictError, "aircraft_avoidance_active", 1):
        laser_propagation.propagate(store, actor=ACTOR, propagation_id=session_id)
    # Adjacent avoidance does not block: cancel and re-declare after.
    laser_safety.cancel_avoidance_window(store, actor=ACTOR, window_id=1)
    laser_safety.create_avoidance_window(
        store,
        actor=ACTOR,
        site_code="cerro-alto",
        starts_at="2027-03-01T22:30:00Z",
        ends_at="2027-03-01T23:00:00Z",
        reason="later overflight",
    )
    assert _blocker_codes(store) == []
    row = laser_propagation.propagate(store, actor=ACTOR, propagation_id=session_id)
    assert row["status"] == "completed"


def test_gating_interlock_and_conditions(store: Store) -> None:
    seed_guide_stars(store)
    _open_shutter(store)
    interlocks.engage_interlock(
        store,
        actor=ACTOR,
        code="lock-1",
        scope=AssetScope("site", "cerro-alto"),
        interlock_type="manual-hold",
        reason="crane work",
    )
    assert _blocker_codes(store) == ["safety_interlock_engaged"]
    interlocks.release_interlock(store, actor="other-op", code="lock-1")
    make_reading(store, wind_speed_ms="20.0")
    report = laser_gate.check_propagation(store, guide_star_code="lgs-1", **WINDOW)
    assert report["conditions_status"] == "unsafe"
    assert _blocker_codes(store) == ["conditions_unsafe"]
    session_id = _approved(store)
    with raises_code(ConflictError, "conditions_unsafe", 1):
        laser_propagation.propagate(store, actor=ACTOR, propagation_id=session_id)


def test_gating_statuses_and_combined_blockers(store: Store) -> None:
    seed_guide_stars(store)
    guide_stars.set_guide_star_status(store, actor=ACTOR, code="lgs-1", status="maintenance")
    ao_systems.set_ao_system_status(store, actor=ACTOR, code="ao-1", status="maintenance")
    codes = _blocker_codes(store)
    assert codes == [
        "laser_not_operational",
        "ao_system_not_operational",
        "laser_shutter_closed",
    ]
    session_id = _approved(store)
    with raises_code(ConflictError, "laser_not_operational", 1):
        laser_propagation.propagate(store, actor=ACTOR, propagation_id=session_id)


def test_propagation_log_filters(store: Store) -> None:
    seed_guide_stars(store)
    log = laser_propagation.propagation_log(store, ao_system_code="ao-1")
    assert log["total_minutes"] == 0
    log = laser_propagation.propagation_log(store, site_code="cerro-alto")
    assert log["total_sessions"] == 0
    log = laser_propagation.propagation_log(store, guide_star_code="lgs-1")
    assert isinstance(log["lasers"], list) and len(log["lasers"]) == 1
    with raises_code(StateError, "guide_star_not_laser", 1):
        laser_propagation.propagation_log(store, guide_star_code="ngs-1")
    with raises_code(NotFoundError, "ao_system_not_found", 1):
        laser_propagation.propagation_log(store, ao_system_code="ghost")
    with raises_code(NotFoundError, "site_not_found", 1):
        laser_propagation.propagation_log(store, site_code="ghost")
