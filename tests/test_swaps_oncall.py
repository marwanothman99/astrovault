"""Swap segregation and approval rechecks; on-call derivation and gaps."""

import pytest

from astrovault import errors, oncall, shift_swaps, shifts, staff
from astrovault.store import Store
from tests.conftest import ACTOR, call_with, make_shift, make_site, make_staff, raises_code
from tests.test_staff import certify

SWAP = {
    "actor": "op-1",
    "code": "swap-1",
    "shift_code": "shift-1",
    "requested_by": "op-1",
    "replacement_staff_code": "op-2",
}


def request(store: Store, **overrides: object) -> dict:
    return call_with(store, shift_swaps.request_swap, SWAP, overrides)


@pytest.fixture()
def swap_roster(roster: Store) -> Store:
    make_staff(roster, "op-3", staff_role="manager")
    make_shift(roster)
    return roster


def test_request_and_approve_reassigns(swap_roster: Store) -> None:
    swap = request(swap_roster, reason="family")
    assert swap["status"] == "pending" and swap["reason"] == "family"
    approved = shift_swaps.approve_swap(swap_roster, actor="op-3", code="swap-1")
    assert approved["status"] == "approved" and approved["decided_by"] == "op-3"
    assert approved["decided_at"]
    assert shifts.get_shift(swap_roster, "shift-1")["staff_code"] == "op-2"
    rows, total = shift_swaps.list_swaps(swap_roster, shift_code="shift-1")
    assert total == 1 and rows[0]["status"] == "approved"
    actions = [r["action"] for r in swap_roster.query("SELECT action FROM audit_log ORDER BY id")]
    assert actions[-3:] == ["swap_request.create", "shift.reassign", "swap_request.approve"]
    with raises_code(errors.StateError, "swap_not_pending", 1):
        shift_swaps.approve_swap(swap_roster, actor="op-3", code="swap-1")


def test_request_refusals(swap_roster: Store) -> None:
    with raises_code(errors.ValidationError, "swap_same_staff", 2):
        request(swap_roster, replacement_staff_code="op-1")
    with raises_code(errors.ConflictError, "swap_requester_mismatch", 1):
        request(swap_roster, requested_by="op-2", replacement_staff_code="op-3")
    with raises_code(errors.NotFoundError, "shift_not_found", 1):
        request(swap_roster, shift_code="ghost-1")
    with raises_code(errors.NotFoundError, "staff_member_not_found", 1):
        request(swap_roster, replacement_staff_code="ghost-1")
    request(swap_roster)
    with raises_code(errors.ConflictError, "swap_already_pending", 1):
        request(swap_roster, code="swap-2", replacement_staff_code="op-3")
    shifts.set_shift_status(swap_roster, actor=ACTOR, code="shift-1", status="active")
    with raises_code(errors.StateError, "shift_not_swappable", 1):
        shift_swaps.approve_swap(swap_roster, actor="op-3", code="swap-1")


def test_segregation_and_reject_cancel(swap_roster: Store) -> None:
    request(swap_roster)
    with raises_code(errors.PermissionDeniedError, "swap_segregation", 1):
        shift_swaps.approve_swap(swap_roster, actor="op-1", code="swap-1")
    with raises_code(errors.PermissionDeniedError, "swap_segregation", 1):
        shift_swaps.reject_swap(swap_roster, actor="op-1", code="swap-1", reason="no")
    with raises_code(errors.ValidationError, "blank_field", 2):
        shift_swaps.reject_swap(swap_roster, actor="op-3", code="swap-1", reason=" ")
    with raises_code(errors.PermissionDeniedError, "swap_cancel_forbidden", 1):
        shift_swaps.cancel_swap(swap_roster, actor="op-3", code="swap-1")
    rejected = shift_swaps.reject_swap(
        swap_roster, actor="op-3", code="swap-1", reason="op-2 lacks dome cover"
    )
    assert rejected["status"] == "rejected"
    assert rejected["rejection_reason"] == "op-2 lacks dome cover"
    assert shifts.get_shift(swap_roster, "shift-1")["staff_code"] == "op-1"
    request(swap_roster, code="swap-2")
    cancelled = shift_swaps.cancel_swap(swap_roster, actor="op-1", code="swap-2")
    assert cancelled["status"] == "cancelled"


def test_approval_rechecks_overlap_and_rest(swap_roster: Store) -> None:
    request(swap_roster)
    # After requesting, op-2 picks up an overlapping shift.
    make_shift(swap_roster, "shift-2", staff_code="op-2")
    with raises_code(errors.ConflictError, "shift_overlap", 1):
        shift_swaps.approve_swap(swap_roster, actor="op-3", code="swap-1")
    assert shift_swaps.get_swap(swap_roster, "swap-1")["status"] == "pending"
    shifts.set_shift_status(swap_roster, actor=ACTOR, code="shift-2", status="cancelled")
    # A shift ending 60 minutes before shift-1 breaks op-2's rest instead.
    make_shift(
        swap_roster,
        "shift-3",
        staff_code="op-2",
        starts_at="2027-03-01T15:00:00Z",
        ends_at="2027-03-01T19:00:00Z",
    )
    with raises_code(errors.ConflictError, "shift_rest_violation", 1):
        shift_swaps.approve_swap(swap_roster, actor="op-3", code="swap-1")
    shifts.set_shift_status(swap_roster, actor=ACTOR, code="shift-3", status="cancelled")
    assert (
        shift_swaps.approve_swap(swap_roster, actor="op-3", code="swap-1")["status"] == "approved"
    )


def test_approval_rechecks_active_length_and_certification(swap_roster: Store) -> None:
    certify(swap_roster)
    shifts.set_shift_status(swap_roster, actor=ACTOR, code="shift-1", status="cancelled")
    make_shift(swap_roster, "shift-9", required_certification="dome-operations")
    request(swap_roster, code="swap-9", shift_code="shift-9")
    with raises_code(errors.ConflictError, "certification_missing", 1):
        shift_swaps.approve_swap(swap_roster, actor="op-3", code="swap-9")
    certify(swap_roster, staff_code="op-2")
    staff.set_staff_status(swap_roster, actor=ACTOR, code="op-2", status="on-leave")
    with raises_code(errors.ConflictError, "staff_not_active", 1):
        shift_swaps.approve_swap(swap_roster, actor="op-3", code="swap-9")
    staff.set_staff_status(swap_roster, actor=ACTOR, code="op-2", status="active")
    assert (
        shift_swaps.approve_swap(swap_roster, actor="op-3", code="swap-9")["status"] == "approved"
    )


def test_approval_rechecks_max_length(store: Store) -> None:
    make_site(store)
    make_staff(store, max_shift_minutes=720)
    make_staff(store, "op-2", max_shift_minutes=240)
    make_shift(store)  # 480 minutes: fine for op-1, too long for op-2
    request(store)
    with raises_code(errors.ConflictError, "shift_exceeds_max_minutes", 1):
        shift_swaps.approve_swap(store, actor="mgr-1", code="swap-1")


def oncall_shift(store: Store, code: str, staff_code: str, starts: str, ends: str) -> dict:
    return make_shift(
        store,
        code,
        staff_code=staff_code,
        shift_kind="on-call",
        starts_at=starts,
        ends_at=ends,
    )


@pytest.fixture()
def rota(store: Store) -> Store:
    make_site(store)
    make_staff(store, min_rest_minutes=0)
    make_staff(store, "op-2", min_rest_minutes=0)
    oncall_shift(store, "oc-1", "op-1", "2027-03-01T00:00:00Z", "2027-03-01T12:00:00Z")
    oncall_shift(store, "oc-2", "op-2", "2027-03-01T12:00:00Z", "2027-03-02T00:00:00Z")
    oncall_shift(store, "oc-3", "op-1", "2027-03-03T00:00:00Z", "2027-03-03T12:00:00Z")
    return store


def test_on_call_at_and_next(rota: Store) -> None:
    payload = oncall.on_call_at(rota, site_code="cerro-alto", at="2027-03-01T06:00:00Z")
    assert payload["covered"] is True and payload["staff_codes"] == ["op-1"]
    assert payload["on_call"][0]["full_name"] == "Olive Operator"  # type: ignore[index]
    # Boundary: oc-1 ends and oc-2 starts at noon; exactly one covers.
    payload = oncall.on_call_at(rota, site_code="cerro-alto", at="2027-03-01T12:00:00Z")
    assert payload["staff_codes"] == ["op-2"]
    payload = oncall.on_call_at(rota, site_code="cerro-alto", at="2027-03-02T06:00:00Z")
    assert payload["covered"] is False and payload["on_call"] == []
    nxt = oncall.next_on_call(rota, site_code="cerro-alto", at="2027-03-01T06:00:00Z")
    assert nxt["found"] is True and nxt["next"]["code"] == "oc-2"  # type: ignore[index]
    nxt = oncall.next_on_call(rota, site_code="cerro-alto", at="2027-03-04T00:00:00Z")
    assert nxt["found"] is False and nxt["next"] is None
    with raises_code(errors.NotFoundError, "site_not_found", 1):
        oncall.on_call_at(rota, site_code="nowhere", at="2027-03-01T06:00:00Z")
    with raises_code(errors.ValidationError, "datetime_not_minute_aligned", 2):
        oncall.on_call_at(rota, site_code="cerro-alto", at="2027-03-01T06:00:30Z")


def test_coverage_gaps_merge_and_report(rota: Store) -> None:
    payload = oncall.coverage_gaps(
        rota,
        site_code="cerro-alto",
        starts_at="2027-03-01T00:00:00Z",
        ends_at="2027-03-04T00:00:00Z",
    )
    assert payload["range_minutes"] == 4320
    assert payload["gaps"] == [
        {
            "starts_at": "2027-03-02T00:00:00Z",
            "ends_at": "2027-03-03T00:00:00Z",
            "duration_minutes": 1440,
        },
        {
            "starts_at": "2027-03-03T12:00:00Z",
            "ends_at": "2027-03-04T00:00:00Z",
            "duration_minutes": 720,
        },
    ]
    assert payload["gap_count"] == 2 and payload["gap_minutes"] == 2160
    assert payload["covered_minutes"] == 2160 and payload["fully_covered"] is False
    full = oncall.coverage_gaps(
        rota,
        site_code="cerro-alto",
        starts_at="2027-03-01T00:00:00Z",
        ends_at="2027-03-02T00:00:00Z",
    )
    assert full["fully_covered"] is True and full["gaps"] == []
    # A cancelled on-call shift leaves a gap where it stood.
    shifts.set_shift_status(rota, actor=ACTOR, code="oc-2", status="cancelled")
    payload = oncall.coverage_gaps(
        rota,
        site_code="cerro-alto",
        starts_at="2027-03-01T00:00:00Z",
        ends_at="2027-03-02T00:00:00Z",
    )
    assert payload["gap_minutes"] == 720
    with raises_code(errors.ValidationError, "oncall_range_too_long", 2):
        oncall.coverage_gaps(
            rota,
            site_code="cerro-alto",
            starts_at="2027-01-01T00:00:00Z",
            ends_at="2028-06-01T00:00:00Z",
        )


def test_request_on_cancelled_shift_and_holder_changed(swap_roster: Store) -> None:
    request(swap_roster)
    # Simulate a concurrent reassignment between request and approval.
    swap_roster.conn.execute("UPDATE shifts SET staff_code = 'op-3' WHERE code = 'shift-1'")
    with raises_code(errors.ConflictError, "swap_requester_mismatch", 1):
        shift_swaps.approve_swap(swap_roster, actor="mgr-1", code="swap-1")
    swap_roster.conn.execute("UPDATE shifts SET staff_code = 'op-1' WHERE code = 'shift-1'")
    shift_swaps.cancel_swap(swap_roster, actor="op-1", code="swap-1")
    shifts.set_shift_status(swap_roster, actor=ACTOR, code="shift-1", status="cancelled")
    with raises_code(errors.StateError, "shift_not_swappable", 1):
        request(swap_roster, code="swap-2")


def test_on_call_defaults_to_now(rota: Store) -> None:
    payload = oncall.on_call_at(rota, site_code="cerro-alto")
    assert payload["site_code"] == "cerro-alto" and payload["at"]
    nxt = oncall.next_on_call(rota, site_code="cerro-alto")
    assert "found" in nxt
