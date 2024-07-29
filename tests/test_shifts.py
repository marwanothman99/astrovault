"""Shifts: overlap, rest boundaries, length, certification, coverage."""

import pytest

from astrovault import shifts, staff, staffing
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.registry_common import Page
from astrovault.store import Store
from tests.conftest import ACTOR, make_shift, make_site, make_staff, raises_code
from tests.test_staff import certify


@pytest.fixture()
def roster(store: Store) -> Store:
    make_site(store)
    make_staff(store)  # op-1: max 720, rest 480
    make_staff(store, "op-2", email="op-2@example.org", staff_role="engineer")
    return store


def test_create_and_list(roster: Store) -> None:
    shift = make_shift(roster)
    assert shift["status"] == "scheduled" and shift["duration_minutes"] == 480
    assert shifts.get_shift(roster, "shift-1")["staff_code"] == "op-1"
    rows, total = shifts.list_shifts(
        roster, site_code="cerro-alto", staff_code="op-1", shift_kind="night", page=Page()
    )
    assert total == 1 and rows[0]["duration_minutes"] == 480
    _rows, total = shifts.list_shifts(roster, shift_kind="day")
    assert total == 0


def test_create_refusals(roster: Store) -> None:
    with raises_code(NotFoundError, "site_not_found", 1):
        make_shift(roster, site_code="nowhere")
    with raises_code(NotFoundError, "staff_member_not_found", 1):
        make_shift(roster, staff_code="ghost-1")
    with raises_code(ValidationError, "invalid_choice", 2):
        make_shift(roster, shift_kind="graveyard")
    with raises_code(ValidationError, "invalid_time_window", 2):
        make_shift(roster, ends_at="2027-03-01T20:00:00Z")
    with raises_code(ValidationError, "datetime_not_minute_aligned", 2):
        make_shift(roster, starts_at="2027-03-01T20:00:30Z")
    make_shift(roster)
    with raises_code(ConflictError, "shift_exists", 1):
        make_shift(roster, staff_code="op-2")


def test_staff_must_be_active_and_site_live(roster: Store) -> None:
    staff.set_staff_status(roster, actor=ACTOR, code="op-1", status="on-leave")
    with raises_code(ConflictError, "staff_not_active", 1):
        make_shift(roster)
    staff.set_staff_status(roster, actor=ACTOR, code="op-1", status="active")
    from astrovault import sites

    sites.set_site_status(roster, actor=ACTOR, code="cerro-alto", status="maintenance")
    assert make_shift(roster)["site_code"] == "cerro-alto"  # maintenance still rosters
    shifts.set_shift_status(roster, actor=ACTOR, code="shift-1", status="cancelled")
    sites.set_site_status(roster, actor=ACTOR, code="cerro-alto", status="decommissioned")
    with raises_code(ConflictError, "site_decommissioned", 1):
        make_shift(roster, "shift-2")


def test_max_shift_minutes_boundary(roster: Store) -> None:
    exact = make_shift(roster, ends_at="2027-03-02T08:00:00Z")  # exactly 720
    assert exact["duration_minutes"] == 720
    with raises_code(ConflictError, "shift_exceeds_max_minutes", 1) as caught:
        make_shift(
            roster,
            "shift-2",
            staff_code="op-2",
            starts_at="2027-03-01T20:00:00Z",
            ends_at="2027-03-02T08:01:00Z",
        )
    assert "721" in str(caught.value) and "720" in str(caught.value)


def test_overlap_names_clash_and_cancelled_frees(roster: Store) -> None:
    make_shift(roster)
    with raises_code(ConflictError, "shift_overlap", 1) as caught:
        make_shift(
            roster, "shift-2", starts_at="2027-03-02T03:00:00Z", ends_at="2027-03-02T05:00:00Z"
        )
    assert "shift-1" in str(caught.value)
    # A different member may work the same window.
    assert make_shift(roster, "shift-2", staff_code="op-2")["staff_code"] == "op-2"
    # Cancelling frees op-1's slot entirely (no overlap, no rest).
    shifts.set_shift_status(roster, actor=ACTOR, code="shift-1", status="cancelled")
    freed = make_shift(
        roster, "shift-3", starts_at="2027-03-01T21:00:00Z", ends_at="2027-03-01T23:00:00Z"
    )
    assert freed["code"] == "shift-3"


def test_rest_boundaries_both_neighbours(roster: Store) -> None:
    # op-1 rest minimum is 480 minutes; shift-1 runs 20:00 -> 04:00.
    make_shift(roster)
    # Exactly 480 minutes after: allowed.
    after = make_shift(
        roster, "shift-2", starts_at="2027-03-02T12:00:00Z", ends_at="2027-03-02T16:00:00Z"
    )
    assert after["code"] == "shift-2"
    # 479 minutes before shift-1: refused, naming it.
    with raises_code(ConflictError, "shift_rest_violation", 1) as caught:
        make_shift(
            roster, "shift-3", starts_at="2027-03-01T08:00:00Z", ends_at="2027-03-01T12:01:00Z"
        )
    assert "479" in str(caught.value) and "shift-1" in str(caught.value)
    # Exactly 480 before: allowed.
    before = make_shift(
        roster, "shift-3", starts_at="2027-03-01T08:00:00Z", ends_at="2027-03-01T12:00:00Z"
    )
    assert before["code"] == "shift-3"
    # Adjacency is a zero-minute rest gap, refused while minimum > 0.
    make_shift(
        roster,
        "shift-4",
        staff_code="op-2",
        starts_at="2027-03-01T08:00:00Z",
        ends_at="2027-03-01T12:00:00Z",
    )
    with raises_code(ConflictError, "shift_rest_violation", 1):
        make_shift(
            roster,
            "shift-5",
            staff_code="op-2",
            starts_at="2027-03-01T12:00:00Z",
            ends_at="2027-03-01T16:00:00Z",
        )


def test_zero_rest_minimum_allows_adjacency(roster: Store) -> None:
    make_staff(roster, "op-3", email="op-3@example.org", min_rest_minutes=0)
    make_shift(
        roster,
        "shift-1",
        staff_code="op-3",
        starts_at="2027-03-01T08:00:00Z",
        ends_at="2027-03-01T12:00:00Z",
    )
    nxt = make_shift(
        roster,
        "shift-2",
        staff_code="op-3",
        starts_at="2027-03-01T12:00:00Z",
        ends_at="2027-03-01T16:00:00Z",
    )
    assert nxt["code"] == "shift-2"


def test_required_certification_must_cover_shift(roster: Store) -> None:
    with raises_code(ConflictError, "certification_missing", 1):
        make_shift(roster, required_certification="dome-operations")
    certify(roster, issued_on="2026-01-01", expires_on="2027-03-01")
    # Expires on the start date but the shift ends 2027-03-02: refused.
    with raises_code(ConflictError, "certification_expired", 1):
        make_shift(roster, required_certification="dome-operations")
    certify(roster, issued_on="2027-03-01", expires_on="2028-03-01")
    shift = make_shift(roster, required_certification="dome-operations")
    assert shift["required_certification"] == "dome-operations"
    with raises_code(ValidationError, "invalid_choice", 2):
        make_shift(roster, "shift-9", required_certification="rocketry")


def test_shift_status_lifecycle(roster: Store) -> None:
    make_shift(roster)
    assert (
        shifts.set_shift_status(roster, actor=ACTOR, code="shift-1", status="active")["status"]
        == "active"
    )
    with raises_code(StateError, "invalid_transition", 1):
        shifts.set_shift_status(roster, actor=ACTOR, code="shift-1", status="no-show")
    shifts.set_shift_status(roster, actor=ACTOR, code="shift-1", status="completed")
    with raises_code(StateError, "invalid_transition", 1):
        shifts.set_shift_status(roster, actor=ACTOR, code="shift-1", status="cancelled")
    make_shift(
        roster,
        "shift-2",
        staff_code="op-2",
        starts_at="2027-03-05T20:00:00Z",
        ends_at="2027-03-06T04:00:00Z",
    )
    assert (
        shifts.set_shift_status(roster, actor=ACTOR, code="shift-2", status="no-show")["status"]
        == "no-show"
    )


def test_staff_status_blocked_by_live_shift(roster: Store) -> None:
    make_shift(roster)
    with raises_code(ConflictError, "staff_has_live_shifts", 1) as caught:
        staff.set_staff_status(roster, actor=ACTOR, code="op-1", status="on-leave")
    assert "shift-1" in str(caught.value)
    shifts.set_shift_status(roster, actor=ACTOR, code="shift-1", status="completed")
    assert staff.set_staff_status(roster, actor=ACTOR, code="op-1", status="on-leave")[
        "status"
    ] == ("on-leave")


def test_staffing_requirements_upsert_and_list(roster: Store) -> None:
    row = staffing.set_staffing_requirement(
        roster, actor=ACTOR, site_code="cerro-alto", shift_kind="night", min_staff=2
    )
    assert row["min_staff"] == 2
    updated = staffing.set_staffing_requirement(
        roster, actor=ACTOR, site_code="cerro-alto", shift_kind="night", min_staff=1
    )
    assert updated["min_staff"] == 1 and updated["created_at"] == row["created_at"]
    rows, total = staffing.list_staffing_requirements(roster, site_code="cerro-alto")
    assert total == 1 and rows[0]["shift_kind"] == "night"
    with raises_code(NotFoundError, "site_not_found", 1):
        staffing.set_staffing_requirement(
            roster, actor=ACTOR, site_code="nowhere", shift_kind="night", min_staff=1
        )
    with raises_code(ValidationError, "out_of_range", 2):
        staffing.set_staffing_requirement(
            roster, actor=ACTOR, site_code="cerro-alto", shift_kind="night", min_staff=101
        )


def test_coverage_report_counts_distinct_staff(roster: Store) -> None:
    staffing.set_staffing_requirement(
        roster, actor=ACTOR, site_code="cerro-alto", shift_kind="night", min_staff=2
    )
    staffing.set_staffing_requirement(
        roster, actor=ACTOR, site_code="cerro-alto", shift_kind="on-call", min_staff=1
    )
    make_shift(roster)  # op-1 night, crosses midnight
    report = staffing.coverage_report(roster, site_code="cerro-alto", on_date="2027-03-01")
    by_kind = {row["shift_kind"]: row for row in report["rows"]}  # type: ignore[attr-defined]
    assert by_kind["night"] == {
        "shift_kind": "night",
        "min_staff": 2,
        "rostered_staff": 1,
        "deficit": 1,
        "understaffed": True,
    }
    assert by_kind["on-call"]["deficit"] == 1
    assert by_kind["day"]["understaffed"] is False  # no requirement configured
    assert report["understaffed"] is True and report["understaffed_kinds"] == 2
    # The same night shift also covers the date it ends on.
    next_day = staffing.coverage_report(
        roster, site_code="cerro-alto", on_date="2027-03-02", shift_kind="night"
    )
    assert next_day["rows"][0]["rostered_staff"] == 1  # type: ignore[index]
    # Roster op-2 and an on-call; coverage is met. No-show does not count.
    make_shift(roster, "shift-2", staff_code="op-2")
    make_shift(
        roster,
        "shift-3",
        staff_code="op-2",
        shift_kind="on-call",
        starts_at="2027-03-01T08:00:00Z",
        ends_at="2027-03-01T12:00:00Z",
    )
    shifts.set_shift_status(roster, actor=ACTOR, code="shift-3", status="no-show")
    report = staffing.coverage_report(roster, site_code="cerro-alto", on_date="2027-03-01")
    assert report["understaffed_kinds"] == 1  # on-call still short
    with raises_code(NotFoundError, "site_not_found", 1):
        staffing.coverage_report(roster, site_code="nowhere", on_date="2027-03-01")
    with raises_code(ValidationError, "invalid_date", 2):
        staffing.coverage_report(roster, site_code="cerro-alto", on_date="01/03/2027")
