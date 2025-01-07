"""Follow-up requests: segregation, expiry, atomic scheduling, interrupt."""

import pytest

from astrovault.errors import ConflictError, NotFoundError, PermissionDeniedError, StateError
from astrovault.followup_schedule import interrupt_run, response_report, schedule_followup
from astrovault.followups import (
    approve_followup,
    complete_followup,
    create_followup,
    decline_followup,
    expire_followup,
    get_followup,
    list_followups,
)
from astrovault.notifications import list_notifications
from astrovault.registry_common import Page
from astrovault.run_lifecycle import start_run
from astrovault.runs import consumed_minutes, create_run, get_run
from astrovault.store import Store
from tests.conftest import ACTOR, call_with, make_proposal, raises_code
from tests.test_runs import book, seed_network
from tests.test_transients import make_event

REQUESTER = "requester"
APPROVER = "approver"


@pytest.fixture()
def followup_store(store: Store) -> Store:
    seed_network(store)  # allocation 1: 600 minutes on tel-1, PI pi-1
    make_event(store)
    return store


def make_followup(store: Store, code: str = "fu-1", **overrides: object) -> dict:
    defaults: dict[str, object] = {
        "actor": REQUESTER,
        "code": code,
        "event_code": "evt-1",
        "telescope_code": "tel-1",
        "instrument_code": "cam-1",
        "allocation_id": 1,
        "requested_minutes": 60,
        "expires_at": "2027-03-05T00:00:00Z",
    }
    return call_with(store, create_followup, defaults, overrides)


def approved(store: Store, code: str = "fu-1", **overrides: object) -> dict:
    make_followup(store, code, **overrides)
    return approve(store, code)


def schedule(store: Store, code: str = "fu-1", **overrides: object) -> dict:
    defaults: dict[str, object] = {
        "code": code,
        "run_code": "run-fu",
        "starts_at": "2027-03-02T20:00:00Z",
        "observer_code": "pi-1",
    }
    return call_with(store, schedule_followup, defaults, overrides)


def interrupt(store: Store, code: str = "fu-1", **overrides: object) -> dict:
    defaults: dict[str, object] = {
        "code": code,
        "run_code": "run-1",
        "actual_minutes": 10,
        "reason": "burst",
        "at": "2027-03-01T20:30:00Z",
    }
    return call_with(store, interrupt_run, defaults, overrides)


def approve(store: Store, code: str = "fu-1", **overrides: object) -> dict:
    defaults: dict[str, object] = {"code": code, "at": "2027-03-01T21:00:00Z"}
    return call_with(store, approve_followup, {"actor": APPROVER, **defaults}, overrides)


def expire(store: Store, code: str = "fu-1", **overrides: object) -> dict:
    defaults: dict[str, object] = {"code": code, "at": "2027-03-02T01:00:00Z"}
    return call_with(store, expire_followup, defaults, overrides)


def test_request_creation_rules(followup_store: Store) -> None:
    request = make_followup(followup_store)
    assert request["status"] == "requested" and request["requested_by"] == REQUESTER
    assert request["proposal_code"] == "prop-1"  # derived from the allocation
    assert request["is_expired"] is False
    bare = make_followup(followup_store, "fu-bare", allocation_id=None, instrument_code=None)
    assert bare["allocation_id"] is None and bare["proposal_code"] is None
    with raises_code(ConflictError, "followup_request_exists"):
        make_followup(followup_store)
    with raises_code(NotFoundError, "transient_event_not_found"):
        make_followup(followup_store, "fu-x", event_code="ghost")
    with raises_code(ConflictError, "followup_expiry_before_discovery"):
        make_followup(followup_store, "fu-x", expires_at="2027-03-01T19:00:00Z")
    make_proposal(followup_store, "prop-2")
    with raises_code(ConflictError, "allocation_proposal_mismatch"):
        make_followup(followup_store, "fu-x", proposal_code="prop-2")
    rows, total = list_followups(followup_store, event_code="evt-1", as_of="2027-03-02T00:00:00Z")
    assert total == 2
    with raises_code(NotFoundError, "transient_event_not_found"):
        list_followups(followup_store, event_code="ghost")


def test_approval_segregation_and_decline(followup_store: Store) -> None:
    make_followup(followup_store)
    with raises_code(PermissionDeniedError, "followup_segregation", exit_code=1):
        approve(followup_store, actor=REQUESTER)
    with raises_code(PermissionDeniedError, "followup_segregation"):
        decline_followup(
            followup_store, actor=REQUESTER, code="fu-1", reason="no", at="2027-03-01T21:00:00Z"
        )
    row = approve(followup_store)
    assert row["status"] == "approved" and row["approved_by"] == APPROVER
    with raises_code(StateError, "invalid_transition"):
        approve(followup_store, at="2027-03-01T22:00:00Z")
    make_followup(followup_store, "fu-2")
    declined = decline_followup(
        followup_store,
        actor=APPROVER,
        code="fu-2",
        reason="too faint",
        at="2027-03-01T21:00:00Z",
    )
    assert declined["status"] == "declined" and declined["decline_reason"] == "too faint"


def test_expiry_derived_and_stored(followup_store: Store) -> None:
    make_followup(followup_store, expires_at="2027-03-02T00:00:00Z")
    flagged = get_followup(followup_store, "fu-1", as_of="2027-03-02T00:00:00Z")
    assert flagged["is_expired"] is True and flagged["status"] == "requested"
    rows, total = list_followups(
        followup_store, Page(), as_of="2027-03-02T00:00:00Z", expired_only=True
    )
    assert total == 1 and rows[0]["is_expired"] is True
    with raises_code(StateError, "followup_expired"):
        approve(followup_store, at="2027-03-02T00:00:00Z")
    with raises_code(StateError, "followup_not_expired"):
        expire(followup_store, at="2027-03-01T23:00:00Z")
    expired = expire(followup_store)
    assert expired["status"] == "expired" and expired["is_expired"] is False
    with raises_code(StateError, "invalid_transition"):
        expire(followup_store, at="2027-03-02T02:00:00Z")


def test_schedule_creates_run_atomically(followup_store: Store) -> None:
    approved(followup_store)
    result = schedule(followup_store)
    assert result["status"] == "scheduled" and result["run_code"] == "run-fu"
    run = get_run(followup_store, "run-fu")
    assert run["starts_at"] == "2027-03-02T20:00:00Z"
    assert run["ends_at"] == "2027-03-02T21:00:00Z"  # requested 60 minutes
    assert run["allocation_id"] == 1
    event = followup_store.fetch("transient_events", "evt-1", "transient_event")
    assert event["status"] == "following"
    completed = complete_followup(
        followup_store,
        actor=ACTOR,
        code="fu-1",
        completed_at="2027-03-02T21:00:00Z",
    )
    assert completed["status"] == "completed"
    report = response_report(followup_store, as_of="2027-03-03T00:00:00Z")
    # Discovery Mar 1 20:00 -> completion Mar 2 21:00 = 25 hours.
    assert report["events"][0]["response_minutes"] == 1500  # type: ignore[index]
    assert report["mean_response_minutes"] == 1500
    assert report["expired_pending"] == 0


def test_schedule_rollback_on_run_conflict(followup_store: Store) -> None:
    book(followup_store, 1)  # run-1 Mar 1 20:00-23:00 tel-1/cam-1/pi-1
    approved(followup_store)
    with raises_code(ConflictError, "instrument_overlap"):
        schedule(followup_store, starts_at="2027-03-01T21:00:00Z")
    # Nothing half-committed: request still approved, no run, event new.
    assert get_followup(followup_store, "fu-1")["status"] == "approved"
    with raises_code(NotFoundError, "run_not_found"):
        get_run(followup_store, "run-fu")
    event = followup_store.fetch("transient_events", "evt-1", "transient_event")
    assert event["status"] == "new"


def test_schedule_requires_allocation_and_approval(followup_store: Store) -> None:
    make_followup(followup_store, "fu-bare", allocation_id=None)
    with raises_code(StateError, "followup_not_approved"):
        schedule(followup_store, "fu-bare", allocation_id=1)
    approve(followup_store, "fu-bare")
    with raises_code(ConflictError, "followup_allocation_required"):
        schedule(followup_store, "fu-bare")
    # Supplying the allocation at schedule time works and is recorded.
    result = schedule(followup_store, "fu-bare", allocation_id=1)
    assert result["allocation_id"] == 1 and result["status"] == "scheduled"
    # Starting at/after expiry is refused.
    approved(followup_store, "fu-late", expires_at="2027-03-02T00:00:00Z")
    with raises_code(StateError, "followup_expired"):
        schedule(followup_store, "fu-late", run_code="run-late", starts_at="2027-03-02T00:00:00Z")


def test_schedule_allocation_minutes_checked(followup_store: Store) -> None:
    # Allocation holds 600 minutes; a 601-minute follow-up cannot book.
    approved(followup_store, requested_minutes=601)
    with raises_code(ConflictError, "allocation_time_exceeded"):
        schedule(followup_store)
    assert get_followup(followup_store, "fu-1")["status"] == "approved"


def test_interrupt_accounting_and_notification(followup_store: Store) -> None:
    book(followup_store, 1)  # run-1: 180 planned minutes of 600
    assert consumed_minutes(followup_store, 1) == 180
    start_run(followup_store, actor=ACTOR, code="run-1")
    approved(followup_store)
    result = interrupt(
        followup_store,
        reason="gamma-ray burst counterpart",
        at="2027-03-01T20:45:00Z",
        actual_minutes=45,
        actor="safety-lead",
    )
    run = get_run(followup_store, "run-1")
    assert run["status"] == "interrupted" and run["actual_minutes"] == 45
    assert run["interrupted_by_followup_code"] == "fu-1"
    assert run["interruption_reason"] == "gamma-ray burst counterpart"
    assert run["interrupted_at"] == "2027-03-01T20:45:00Z"
    # Only the 45 actual minutes stay consumed; 135 are freed.
    assert consumed_minutes(followup_store, 1) == 45
    assert result["status"] == "approved"  # still schedulable
    assert result["interrupted_run_code"] == "run-1"
    rows, total = list_notifications(followup_store, kind="run-interrupted")
    assert total == 1 and rows[0]["recipient_email"] == "pi-1@example.org"
    assert "run-1" in rows[0]["subject"]
    # The freed window no longer blocks overlap: schedule into it.
    scheduled = schedule(followup_store, starts_at="2027-03-01T21:00:00Z")
    assert scheduled["status"] == "scheduled"
    assert consumed_minutes(followup_store, 1) == 45 + 60


def test_interrupt_rules(followup_store: Store) -> None:
    book(followup_store, 1)
    make_followup(followup_store)
    with raises_code(StateError, "followup_not_approved"):
        interrupt(followup_store)
    approve(followup_store, at="2027-03-01T20:15:00Z")
    with raises_code(StateError, "followup_expired"):
        interrupt(followup_store, at="2027-03-06T00:00:00Z")
    interrupt(followup_store)
    with raises_code(ConflictError, "followup_already_interrupted"):
        interrupt(followup_store, reason="again", at="2027-03-01T20:40:00Z")
    # An already-interrupted run cannot be interrupted again.
    create_run(
        followup_store,
        actor=ACTOR,
        code="run-2",
        allocation_id=1,
        telescope_code="tel-1",
        observer_code="pi-1",
        starts_at="2027-03-02T20:00:00Z",
        ends_at="2027-03-02T21:00:00Z",
    )
    approved(followup_store, "fu-2")
    interrupt(followup_store, "fu-2", run_code="run-2", at="2027-03-01T21:00:00Z", actual_minutes=0)
    approved(followup_store, "fu-3")
    with raises_code(StateError, "already_in_state"):
        interrupt(
            followup_store, "fu-3", run_code="run-2", at="2027-03-01T21:30:00Z", actual_minutes=0
        )


def test_response_report_expired_pending(followup_store: Store) -> None:
    make_followup(followup_store, expires_at="2027-03-02T00:00:00Z")
    make_event(followup_store, "evt-2", source="manual")
    report = response_report(followup_store, as_of="2027-03-03T00:00:00Z")
    assert report["expired_pending"] == 1 and report["pending_followups"] == 0
    assert report["total_events"] == 2 and report["responded_count"] == 0
    assert report["mean_response_minutes"] is None
    by_code = {row["event_code"]: row for row in report["events"]}  # type: ignore[union-attr]
    assert by_code["evt-1"]["expired_pending"] == 1
    assert by_code["evt-1"]["response_minutes"] is None
    assert by_code["evt-2"]["followups"] == 0
    with raises_code(StateError, "invalid_transition"):
        complete_followup(followup_store, actor=ACTOR, code="fu-1")


def test_followup_edge_branches(followup_store: Store) -> None:
    from astrovault.transients import set_transient_status
    from tests.test_runs import seed_second_telescope

    # Closed events take no new requests.
    make_event(followup_store, "evt-closed", source="manual")
    set_transient_status(followup_store, actor=ACTOR, code="evt-closed", status="closed")
    with raises_code(StateError, "transient_event_closed"):
        make_followup(followup_store, "fu-closed", event_code="evt-closed")
    # Expired-only listing honours a status filter.
    make_followup(followup_store, expires_at="2027-03-02T00:00:00Z")
    rows, total = list_followups(
        followup_store,
        Page(status="requested"),
        as_of="2027-03-03T00:00:00Z",
        expired_only=True,
    )
    assert total == 1 and rows[0]["code"] == "fu-1"
    rows, total = list_followups(
        followup_store,
        Page(status="approved"),
        as_of="2027-03-03T00:00:00Z",
        expired_only=True,
    )
    assert total == 0
    # Completing before the run starts is refused; a second follow-up
    # for an already-following event schedules without a status move.
    approved(followup_store, "fu-2")
    schedule(followup_store, "fu-2", run_code="run-fu2")
    with raises_code(ConflictError, "followup_completed_before_run"):
        complete_followup(
            followup_store,
            actor=ACTOR,
            code="fu-2",
            completed_at="2027-03-02T19:00:00Z",
        )
    approved(followup_store, "fu-3")
    result = schedule(followup_store, "fu-3", run_code="run-fu3", starts_at="2027-03-03T20:00:00Z")
    assert result["status"] == "scheduled"
    # Interrupting a run on another telescope is refused.
    allocation_two = seed_second_telescope(followup_store)
    book(
        followup_store,
        allocation_two,
        code="run-other",
        telescope_code="tel-2",
        instrument_code=None,
        observer_code="co-1",
        starts_at="2027-03-04T20:00:00Z",
        ends_at="2027-03-04T21:00:00Z",
    )
    approved(followup_store, "fu-4")
    with raises_code(ConflictError, "interrupt_telescope_mismatch"):
        interrupt(
            followup_store,
            "fu-4",
            run_code="run-other",
            at="2027-03-01T21:00:00Z",
            actual_minutes=0,
        )


def test_request_minutes_and_expiry_boundaries(followup_store: Store) -> None:
    accepted = [
        ("fu-min-1", 1, "2027-03-01T20:01:00Z"),
        ("fu-min-15", 15, "2027-03-01T21:00:00Z"),
        ("fu-min-240", 240, "2027-03-02T20:00:00Z"),
        ("fu-min-1440", 1440, "2027-04-01T20:00:00Z"),
    ]
    for code, minutes, expires_at in accepted:
        request = make_followup(
            followup_store, code, requested_minutes=minutes, expires_at=expires_at
        )
        assert request["requested_minutes"] == minutes, code
        assert request["expires_at"] == expires_at, code
        assert request["status"] == "requested", code
    for minutes in (0, -1, 1441, 10_000):
        with raises_code(Exception, "out_of_range"):
            make_followup(followup_store, "fu-bad-minutes", requested_minutes=minutes)
    for expires_at in (
        "2027-03-01T19:59:00Z",
        "2027-03-01T20:00:00Z",
    ):
        with raises_code(ConflictError, "followup_expiry_before_discovery"):
            make_followup(followup_store, "fu-bad-expiry", expires_at=expires_at)


def test_followup_list_filters(followup_store: Store) -> None:
    make_event(followup_store, "evt-2", source="manual")
    make_followup(followup_store, "fu-a", requested_minutes=30)
    make_followup(followup_store, "fu-b", event_code="evt-2", requested_minutes=45)
    make_followup(followup_store, "fu-c", allocation_id=None, instrument_code=None)
    approve(followup_store, "fu-a")
    decline_followup(
        followup_store,
        actor=APPROVER,
        code="fu-b",
        reason="not now",
        at="2027-03-01T21:00:00Z",
    )
    checks = [
        ({"event_code": "evt-1"}, 2, {"fu-a", "fu-c"}),
        ({"event_code": "evt-2"}, 1, {"fu-b"}),
        ({"proposal_code": "prop-1"}, 2, {"fu-a", "fu-b"}),
        ({"telescope_code": "tel-1"}, 3, {"fu-a", "fu-b", "fu-c"}),
        ({"requested_by": REQUESTER}, 3, {"fu-a", "fu-b", "fu-c"}),
        ({"requested_by": "nobody"}, 0, set()),
    ]
    for filters, expected_total, expected_codes in checks:
        rows, total = list_followups(followup_store, as_of="2027-03-02T00:00:00Z", **filters)
        assert total == expected_total, filters
        assert {row["code"] for row in rows} == expected_codes, filters
    for status, expected_codes in [
        ("requested", {"fu-c"}),
        ("approved", {"fu-a"}),
        ("declined", {"fu-b"}),
        ("scheduled", set()),
        ("completed", set()),
        ("expired", set()),
    ]:
        rows, total = list_followups(
            followup_store, Page(status=status), as_of="2027-03-02T00:00:00Z"
        )
        assert total == len(expected_codes), status
        assert {row["code"] for row in rows} == expected_codes, status


def test_response_report_multiple_events_and_paging(followup_store: Store) -> None:
    # evt-1 completes after 25h; evt-2 after 2h; evt-3 never responds.
    approved(followup_store, "fu-slow")
    schedule(followup_store, "fu-slow", run_code="run-slow")
    complete_followup(
        followup_store,
        actor=ACTOR,
        code="fu-slow",
        completed_at="2027-03-02T21:00:00Z",
    )
    make_event(followup_store, "evt-2", source="manual")
    approved(followup_store, "fu-fast", event_code="evt-2", requested_minutes=30)
    schedule(
        followup_store,
        "fu-fast",
        run_code="run-fast",
        starts_at="2027-03-01T21:30:00Z",
    )
    complete_followup(
        followup_store,
        actor=ACTOR,
        code="fu-fast",
        completed_at="2027-03-01T22:00:00Z",
    )
    make_event(followup_store, "evt-3", source="neutrino")
    make_followup(
        followup_store,
        "fu-stale",
        event_code="evt-3",
        expires_at="2027-03-02T00:00:00Z",
    )
    report = response_report(followup_store, as_of="2027-03-03T00:00:00Z")
    assert report["total_events"] == 3
    assert report["responded_count"] == 2
    assert report["completed_followups"] == 2
    assert report["expired_pending"] == 1
    assert report["pending_followups"] == 0
    # Mean of 1500 and 120 minutes, exact integer division.
    assert report["mean_response_minutes"] == 810
    by_code = {row["event_code"]: row for row in report["events"]}  # type: ignore[union-attr]
    assert by_code["evt-1"]["response_minutes"] == 1500
    assert by_code["evt-1"]["first_completed_at"] == "2027-03-02T21:00:00Z"
    assert by_code["evt-2"]["response_minutes"] == 120
    assert by_code["evt-2"]["completed_followups"] == 1
    assert by_code["evt-3"]["response_minutes"] is None
    assert by_code["evt-3"]["expired_pending"] == 1
    first_page = response_report(followup_store, as_of="2027-03-03T00:00:00Z", limit=1)
    assert first_page["event_count"] == 1
    assert first_page["events"][0]["event_code"] == "evt-1"  # type: ignore[index]
    second_page = response_report(followup_store, as_of="2027-03-03T00:00:00Z", limit=1, offset=1)
    assert second_page["events"][0]["event_code"] == "evt-2"  # type: ignore[index]
    third_page = response_report(followup_store, as_of="2027-03-03T00:00:00Z", limit=1, offset=2)
    assert third_page["events"][0]["event_code"] == "evt-3"  # type: ignore[index]


def test_interrupt_actual_minutes_boundaries(followup_store: Store) -> None:
    book(followup_store, 1)  # run-1 planned 180 minutes; cap is 240.
    approved(followup_store)
    with raises_code(Exception, "out_of_range"):
        interrupt(followup_store, actual_minutes=241)
    with raises_code(Exception, "out_of_range"):
        interrupt(followup_store, actual_minutes=-1)
    result = interrupt(followup_store, actual_minutes=240, reason="overran before override")
    assert result["interrupted_run"]["actual_minutes"] == 240  # type: ignore[index]
    assert consumed_minutes(followup_store, 1) == 240
    assert get_run(followup_store, "run-1")["status"] == "interrupted"
