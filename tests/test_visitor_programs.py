"""Visitor programs and bookings: capacity, waitlist, refunds, report."""

import pytest

from astrovault.bookings import (
    cancel_booking,
    check_in_booking,
    create_booking,
    get_booking,
    list_bookings,
    mark_no_show,
)
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.people import set_investigator_status
from astrovault.registry_common import Page
from astrovault.sites import create_site, set_site_status
from astrovault.store import Store
from astrovault.visitor_programs import (
    create_program,
    get_program,
    list_programs,
    program_report,
    set_program_status,
)
from tests.conftest import ACTOR, call_with, raises_code

DAY = "2027-04-10"


def make_program(store: Store, code: str = "pub-night", **overrides: object) -> dict:
    return call_with(
        store,
        create_program,
        {
            "actor": ACTOR,
            "code": code,
            "site_code": "cerro-alto",
            "name": "Public Night",
            "kind": "public-night",
            "starts_at": f"{DAY}T20:00:00Z",
            "ends_at": f"{DAY}T23:00:00Z",
            "capacity": 10,
            "ticket_price": "12.50",
        },
        overrides,
    )  # type: ignore[arg-type]


def open_program(store: Store, code: str = "pub-night", **overrides: object) -> dict:
    make_program(store, code, **overrides)
    return set_program_status(store, actor=ACTOR, code=code, status="open")


def book(store: Store, code: str, party: int, **overrides: object) -> dict:
    return call_with(
        store,
        create_booking,
        {
            "actor": ACTOR,
            "code": code,
            "program_code": "pub-night",
            "visitor_name": f"Visitor {code}",
            "visitor_email": f"{code}@example.org",
            "party_size": party,
        },
        overrides,
    )  # type: ignore[arg-type]


def test_program_creation_rules(assets: Store) -> None:
    program = make_program(assets, guide_code="pi-1")
    assert program["status"] == "draft"
    assert program["ticket_price_cents"] == 1250 and program["ticket_price"] == "12.50"
    with raises_code(ConflictError, "program_exists"):
        make_program(assets)
    with raises_code(NotFoundError, "site_not_found"):
        make_program(assets, "elsewhere", site_code="nowhere")
    with raises_code(NotFoundError, "investigator_not_found"):
        make_program(assets, "guideless", guide_code="ghost-1")
    set_investigator_status(assets, actor=ACTOR, code="rev-1", status="departed")
    with raises_code(ConflictError, "guide_not_active"):
        make_program(assets, "departed-guide", guide_code="rev-1")
    with pytest.raises(ValidationError):  # fractional cents are refused
        make_program(assets, "odd-price", ticket_price="1.005")
    with pytest.raises(ValidationError):  # negative price
        make_program(assets, "free-ish", ticket_price="-1")
    with pytest.raises(ValidationError):  # zero capacity
        make_program(assets, "no-seats", capacity=0)
    with pytest.raises(ValidationError):  # unknown kind
        make_program(assets, "party", kind="rave")
    with pytest.raises(ValidationError):  # ends before it starts
        make_program(assets, "backwards", ends_at=f"{DAY}T19:00:00Z")
    create_site(
        assets,
        actor=ACTOR,
        code="old-site",
        name="Old",
        latitude_deg=0,
        longitude_deg=0,
        elevation_m=100,
    )
    set_site_status(assets, actor=ACTOR, code="old-site", status="decommissioned")
    with raises_code(ConflictError, "site_decommissioned"):
        make_program(assets, "too-late", site_code="old-site")


def test_program_listing_filters(assets: Store) -> None:
    open_program(assets)
    make_program(assets, "school", kind="school-visit", guide_code="pi-1", ticket_price="0")
    rows, total = list_programs(assets, kind="school-visit")
    assert total == 1 and rows[0]["code"] == "school" and rows[0]["ticket_price"] == "0.00"
    rows, total = list_programs(assets, site_code="cerro-alto", page=Page(status="open"))
    assert total == 1 and rows[0]["code"] == "pub-night"
    rows, total = list_programs(assets, guide_code="pi-1", page=Page(search="school"))
    assert total == 1
    with raises_code(NotFoundError, "program_not_found"):
        get_program(assets, "nowhere")


def test_booking_capacity_waitlist_and_full_status(assets: Store) -> None:
    make_program(assets, capacity=5)
    with raises_code(StateError, "program_not_open"):  # still a draft
        book(assets, "early", 1)
    set_program_status(assets, actor=ACTOR, code="pub-night", status="open")
    first = book(assets, "bk-1", 3)
    assert first["status"] == "confirmed" and first["amount_cents"] == 3750
    assert first["amount"] == "37.50"
    with raises_code(ConflictError, "program_capacity_exceeded"):
        book(assets, "bk-2", 3)  # only 2 seats left, no waitlist flag
    waiting = book(assets, "bk-2", 3, waitlist=True)
    assert waiting["status"] == "waitlisted"
    book(assets, "bk-3", 2)  # takes the last seats
    assert get_program(assets, "pub-night")["status"] == "full"
    with raises_code(ConflictError, "program_capacity_exceeded"):
        book(assets, "bk-4", 1)
    assert book(assets, "bk-4", 1, waitlist=True)["status"] == "waitlisted"
    with raises_code(ConflictError, "party_exceeds_capacity"):
        book(assets, "bk-5", 6, waitlist=True)  # can never fit, even waitlisted
    with raises_code(ValidationError, "invalid_email"):
        book(assets, "bk-6", 1, visitor_email="not-an-email", waitlist=True)
    with pytest.raises(ValidationError):
        book(assets, "bk-7", 0)
    with raises_code(ConflictError, "booking_exists"):
        book(assets, "bk-1", 1, waitlist=True)
    rows, total = list_bookings(assets, program_code="pub-night", page=Page(status="waitlisted"))
    assert total == 2 and {row["code"] for row in rows} == {"bk-2", "bk-4"}
    with raises_code(NotFoundError, "program_not_found"):
        list_bookings(assets, program_code="nowhere")
    with raises_code(NotFoundError, "booking_not_found"):
        get_booking(assets, "nowhere")


def test_waitlist_promotion_skips_oversized_parties(assets: Store) -> None:
    open_program(assets, capacity=6)
    book(assets, "bk-1", 4)
    book(assets, "bk-2", 2)  # full
    book(assets, "bk-3", 3, waitlist=True)  # head of waitlist, needs 3
    book(assets, "bk-4", 2, waitlist=True)
    book(assets, "bk-5", 1, waitlist=True)
    cancelled = cancel_booking(assets, actor=ACTOR, code="bk-2")  # frees 2
    assert cancelled["refund_cents"] == 2500 and cancelled["refund"] == "25.00"
    # bk-3 (party 3) is skipped and keeps its place; bk-4 (party 2) promotes.
    assert cancelled["promoted_booking_codes"] == ["bk-4"]
    assert get_booking(assets, "bk-3")["status"] == "waitlisted"
    assert get_booking(assets, "bk-4")["status"] == "confirmed"
    assert get_program(assets, "pub-night")["status"] == "full"
    cancelled = cancel_booking(assets, actor=ACTOR, code="bk-1")  # frees 4
    assert cancelled["promoted_booking_codes"] == ["bk-3", "bk-5"]  # FIFO order
    assert get_program(assets, "pub-night")["status"] == "full"
    # Cancelling a waitlisted booking refunds nothing and promotes nobody.
    book(assets, "bk-6", 1, waitlist=True)
    cancelled = cancel_booking(assets, actor=ACTOR, code="bk-6")
    assert cancelled["refund_cents"] == 0 and cancelled["promoted_booking_codes"] == []
    with pytest.raises(StateError):  # cancelled is terminal
        cancel_booking(assets, actor=ACTOR, code="bk-6")
    promotions = [
        row for row in assets.query("SELECT action FROM audit_log WHERE action = 'booking.promote'")
    ]
    assert len(promotions) == 3  # every promotion is audited


def test_check_in_window_and_no_show(assets: Store) -> None:
    open_program(assets)
    book(assets, "bk-1", 2)
    book(assets, "bk-2", 1)
    with raises_code(StateError, "outside_check_in_window"):
        check_in_booking(assets, actor=ACTOR, code="bk-1", at=f"{DAY}T17:59:00Z")
    checked = check_in_booking(assets, actor=ACTOR, code="bk-1", at=f"{DAY}T18:00:00Z")
    assert checked["status"] == "checked-in" and checked["checked_in_at"] == f"{DAY}T18:00:00Z"
    with pytest.raises(StateError):  # already checked in
        check_in_booking(assets, actor=ACTOR, code="bk-1", at=f"{DAY}T20:30:00Z")
    with raises_code(StateError, "program_not_ended"):
        mark_no_show(assets, actor=ACTOR, code="bk-2", at=f"{DAY}T23:00:00Z")
    assert (
        mark_no_show(assets, actor=ACTOR, code="bk-2", at="2027-04-11T00:00:00Z")["status"]
        == "no-show"
    )
    with pytest.raises(StateError):  # checked-in cannot cancel
        cancel_booking(assets, actor=ACTOR, code="bk-1")


def test_program_completion_rules(assets: Store) -> None:
    open_program(assets)
    book(assets, "bk-1", 2)
    book(assets, "bk-2", 8)
    book(assets, "bk-3", 1, waitlist=True)
    check_in_booking(assets, actor=ACTOR, code="bk-1", at=f"{DAY}T20:05:00Z")
    with raises_code(StateError, "program_not_ended"):
        set_program_status(
            assets, actor=ACTOR, code="pub-night", status="completed", at=f"{DAY}T22:00:00Z"
        )
    with raises_code(StateError, "program_full_is_derived"):
        set_program_status(assets, actor=ACTOR, code="pub-night", status="full")
    done = set_program_status(
        assets, actor=ACTOR, code="pub-night", status="completed", at="2027-04-11T01:00:00Z"
    )
    assert done["status"] == "completed"
    assert done["bookings_no_show"] == 1 and done["bookings_cancelled"] == 1
    assert get_booking(assets, "bk-1")["status"] == "checked-in"
    assert get_booking(assets, "bk-2")["status"] == "no-show"
    assert get_booking(assets, "bk-3")["status"] == "cancelled"
    with pytest.raises(StateError):  # completed is terminal
        set_program_status(assets, actor=ACTOR, code="pub-night", status="open")


def test_program_completion_override_is_audited(assets: Store) -> None:
    open_program(assets, "lecture-1", kind="lecture")
    done = set_program_status(
        assets,
        actor=ACTOR,
        code="lecture-1",
        status="completed",
        at=f"{DAY}T21:00:00Z",
        override_reason="speaker finished early",
    )
    assert done["status"] == "completed"
    audit = assets.query_one(
        "SELECT detail FROM audit_log WHERE entity_id = 'lecture-1' "
        "AND action = 'program.status' ORDER BY id DESC"
    )
    assert audit is not None and "speaker finished early" in str(audit["detail"])


def test_program_cancellation_refunds_confirmed(assets: Store) -> None:
    open_program(assets, capacity=5)
    book(assets, "bk-1", 3)  # $37.50 confirmed
    book(assets, "bk-2", 2)
    check_in_booking(assets, actor=ACTOR, code="bk-2", at=f"{DAY}T20:10:00Z")
    book(assets, "bk-3", 1, waitlist=True)
    cancelled = set_program_status(assets, actor=ACTOR, code="pub-night", status="cancelled")
    assert cancelled["status"] == "cancelled"
    assert cancelled["bookings_cancelled"] == 2  # confirmed + waitlisted
    assert cancelled["refunded_cents"] == 3750  # confirmed only; waitlist uncharged
    assert get_booking(assets, "bk-1")["refund_cents"] == 3750
    assert get_booking(assets, "bk-3")["refund_cents"] == 0
    assert get_booking(assets, "bk-2")["status"] == "checked-in"  # already attended
    with raises_code(StateError, "program_not_open"):
        book(assets, "bk-4", 1)


def test_program_report_aggregates(assets: Store) -> None:
    open_program(assets, capacity=10)
    book(assets, "bk-1", 4)
    book(assets, "bk-2", 3)
    book(assets, "bk-3", 2)
    cancel_booking(assets, actor=ACTOR, code="bk-3")  # refund $25.00
    check_in_booking(assets, actor=ACTOR, code="bk-1", at=f"{DAY}T20:05:00Z")
    mark_no_show(assets, actor=ACTOR, code="bk-2", at="2027-04-11T00:30:00Z")
    report = program_report(assets, "pub-night")
    assert report["capacity"] == 10 and report["seated_party_size"] == 4
    assert report["seats_available"] == 6
    by_status = report["bookings_by_status"]
    assert isinstance(by_status, dict)
    assert by_status["checked-in"] == {"bookings": 1, "party_size": 4}
    assert by_status["no-show"] == {"bookings": 1, "party_size": 3}
    assert by_status["cancelled"] == {"bookings": 1, "party_size": 2}
    assert by_status["confirmed"] == {"bookings": 0, "party_size": 0}
    # Revenue: checked-in $50 + no-show $37.50 kept; cancelled refund excluded.
    assert report["revenue_cents"] == 8750 and report["revenue"] == "87.50"
    assert report["refunded_cents"] == 2500 and report["refunded"] == "25.00"
    empty = program_report(assets, "pub-night")
    assert empty["program_code"] == "pub-night"
    with raises_code(NotFoundError, "program_not_found"):
        program_report(assets, "nowhere")


def test_fullness_sync_ignores_non_bookable_programs(assets: Store) -> None:
    from astrovault.visitor_programs import sync_program_fullness

    program = make_program(assets)  # draft: bookings cannot move it
    assert sync_program_fullness(assets, program) == "draft"
    assert get_program(assets, "pub-night")["status"] == "draft"


def test_booking_list_without_program_and_promotion_guard(assets: Store) -> None:
    from astrovault.bookings import _promote_waitlist

    open_program(assets)
    book(assets, "bk-1", 1)
    rows, total = list_bookings(assets)
    assert total == 1 and rows[0]["code"] == "bk-1"
    make_program(assets, "draft-1")
    assert _promote_waitlist(assets, ACTOR, "draft-1") == []
