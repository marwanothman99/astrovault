"""Visitor bookings against a program's capacity.

Capacity is re-read inside the write transaction (confirmed plus checked-in
party sizes), so two writers racing for the last seats cannot both confirm:
the loser either conflicts or, with ``waitlist=True``, joins the waitlist.
Waitlist order is booking creation order (the rowid sequence). When a
confirmed booking cancels, promotion runs in the same transaction: the
waitlist is scanned in order and every party that fits the freed seats is
promoted and audited; a party too large for the seats currently free is
skipped and keeps its place for a later, larger freeing. Promoting only a
strict head-of-line would strand seats behind one oversized party.

Amounts snapshot the ticket price at booking (``party_size`` times the
program's price). Cancelling a confirmed booking refunds its full amount;
a waitlisted booking was never charged, so its refund is zero. Check-in is
allowed from two hours before the program starts until it ends; no-show
marking requires the program to have ended.
"""

from __future__ import annotations

from datetime import timedelta

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import (
    BOOKING_STATUSES,
    BOOKING_TRANSITIONS,
    PROGRAM_BOOKABLE_STATUSES,
)
from astrovault.errors import ConflictError, StateError
from astrovault.store import Row, Store
from astrovault.visitor_programs import decorate_program, seated_seats, sync_program_fullness

CHECK_IN_EARLY_MINUTES = 120
MAX_PARTY_SIZE = 10_000


def decorate_booking(row: Row) -> Row:
    """Attach formatted amounts beside their exact cents."""
    row["amount"] = v.format_money(int(row["amount_cents"]))
    row["refund"] = v.format_money(int(row["refund_cents"]))
    return row


def create_booking(
    store: Store,
    *,
    actor: str,
    code: str,
    program_code: str,
    visitor_name: str,
    visitor_email: str,
    party_size: int,
    waitlist: bool = False,
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    program_code = v.require_code(program_code, "program_code")
    party_size = v.require_int(party_size, "party_size", minimum=1, maximum=MAX_PARTY_SIZE)
    values: dict[str, object] = {
        "code": code,
        "program_code": program_code,
        "visitor_name": v.require_text(visitor_name, "visitor_name", max_length=200),
        "visitor_email": v.require_email(visitor_email, "visitor_email"),
        "party_size": party_size,
    }
    with store.transaction():
        rc.ensure_absent(store, "bookings", code, "booking")
        program = store.fetch("visitor_programs", program_code, "program")
        if program["status"] not in PROGRAM_BOOKABLE_STATUSES:
            raise StateError(
                f"program {program_code} is {program['status']}; "
                "bookings are taken only while it is open",
                code="program_not_open",
            )
        capacity = int(program["capacity"])
        if party_size > capacity:
            raise ConflictError(
                f"a party of {party_size} can never fit program {program_code} "
                f"(capacity {capacity})",
                code="party_exceeds_capacity",
            )
        seats = seated_seats(store, program_code)
        if seats + party_size <= capacity:
            status = "confirmed"
        elif waitlist:
            status = "waitlisted"
        else:
            raise ConflictError(
                f"program {program_code} has {capacity - seats} seat(s) left; "
                f"a party of {party_size} does not fit "
                "(pass --waitlist to join the waitlist)",
                code="program_capacity_exceeded",
            )
        values["status"] = status
        values["amount_cents"] = party_size * int(program["ticket_price_cents"])
        values["refund_cents"] = 0
        rc.insert_row(store, "bookings", values)
        program_status = sync_program_fullness(store, program)
        store.audit(
            actor,
            "booking.create",
            "booking",
            code,
            {
                "program": program_code,
                "party_size": party_size,
                "status": status,
                "amount_cents": values["amount_cents"],
                "program_status": program_status,
            },
        )
        return get_booking(store, code)


def get_booking(store: Store, code: str) -> Row:
    return decorate_booking(store.fetch("bookings", v.require_code(code), "booking"))


def list_bookings(
    store: Store,
    *,
    program_code: str | None = None,
    page: rc.Page | None = None,
) -> tuple[list[Row], int]:
    if program_code is not None:
        store.fetch("visitor_programs", v.require_code(program_code, "program_code"), "program")
    rows, total = rc.list_entities(
        store,
        "bookings",
        statuses=BOOKING_STATUSES,
        search_columns=("code", "visitor_name", "visitor_email"),
        page=page,
        equality=("program_code", program_code),
    )
    return [decorate_booking(row) for row in rows], total


def cancel_booking(store: Store, *, actor: str, code: str) -> Row:
    """Cancel a booking, refund a confirmed amount, promote the waitlist."""
    actor, code = v.require_actor_code(actor, code)
    with store.transaction():
        booking = store.fetch("bookings", code, "booking")
        rc.check_transition(str(booking["status"]), "cancelled", BOOKING_TRANSITIONS, "booking")
        refund = int(booking["amount_cents"]) if booking["status"] == "confirmed" else 0
        store.conn.execute(
            "UPDATE bookings SET status = 'cancelled', refund_cents = ?, updated_at = ? "
            "WHERE code = ?",
            (refund, rc.now_text(), code),
        )
        promoted: list[str] = []
        if booking["status"] == "confirmed":
            promoted = _promote_waitlist(store, actor, str(booking["program_code"]))
        program = store.fetch("visitor_programs", str(booking["program_code"]), "program")
        sync_program_fullness(store, program)
        store.audit(
            actor,
            "booking.cancel",
            "booking",
            code,
            {"refund_cents": refund, "promoted": promoted},
        )
        result = get_booking(store, code)
        result["promoted_booking_codes"] = promoted
        return result


def _promote_waitlist(store: Store, actor: str, program_code: str) -> list[str]:
    """Promote waitlisted parties that fit, in creation order, skipping oversize."""
    program = store.fetch("visitor_programs", program_code, "program")
    if program["status"] not in PROGRAM_BOOKABLE_STATUSES:
        return []
    free = int(program["capacity"]) - seated_seats(store, program_code)
    waiting = store.query(
        "SELECT code, party_size FROM bookings "
        "WHERE program_code = ? AND status = 'waitlisted' ORDER BY rowid",
        (program_code,),
    )
    promoted: list[str] = []
    for candidate in waiting:
        party = int(candidate["party_size"])
        if party > free:
            continue  # keeps its place; a later smaller party may still fit
        store.conn.execute(
            "UPDATE bookings SET status = 'confirmed', updated_at = ? WHERE code = ?",
            (rc.now_text(), candidate["code"]),
        )
        store.audit(
            actor,
            "booking.promote",
            "booking",
            str(candidate["code"]),
            {"program": program_code, "party_size": party},
        )
        promoted.append(str(candidate["code"]))
        free -= party
    return promoted


def check_in_booking(store: Store, *, actor: str, code: str, at: str | None = None) -> Row:
    """Check in a confirmed booking inside the program-day window."""
    actor, code = v.require_actor_code(actor, code)
    moment = v.parse_datetime(at, "at") if at else v.utc_now()
    with store.transaction():
        booking = store.fetch("bookings", code, "booking")
        rc.check_transition(str(booking["status"]), "checked-in", BOOKING_TRANSITIONS, "booking")
        program = decorate_program(
            store.fetch("visitor_programs", str(booking["program_code"]), "program")
        )
        starts = v.parse_datetime(str(program["starts_at"]), "starts_at")
        ends = v.parse_datetime(str(program["ends_at"]), "ends_at")
        opens = starts - timedelta(minutes=CHECK_IN_EARLY_MINUTES)
        if not opens <= moment <= ends:
            raise StateError(
                f"check-in for program {program['code']} runs "
                f"{v.format_datetime(opens)} to {program['ends_at']}; "
                f"{v.format_datetime(moment)} is outside that window",
                code="outside_check_in_window",
            )
        store.conn.execute(
            "UPDATE bookings SET status = 'checked-in', checked_in_at = ?, updated_at = ? "
            "WHERE code = ?",
            (v.format_datetime(moment), rc.now_text(), code),
        )
        store.audit(actor, "booking.check_in", "booking", code, {"program": program["code"]})
        return get_booking(store, code)


def mark_no_show(store: Store, *, actor: str, code: str, at: str | None = None) -> Row:
    """Mark a confirmed booking no-show once the program has ended."""
    actor, code = v.require_actor_code(actor, code)
    moment = v.parse_datetime(at, "at") if at else v.utc_now()
    with store.transaction():
        booking = store.fetch("bookings", code, "booking")
        rc.check_transition(str(booking["status"]), "no-show", BOOKING_TRANSITIONS, "booking")
        program = store.fetch("visitor_programs", str(booking["program_code"]), "program")
        ends = v.parse_datetime(str(program["ends_at"]), "ends_at")
        if moment <= ends:
            raise StateError(
                f"program {program['code']} ends at {program['ends_at']}; "
                "a no-show can only be marked after it ends",
                code="program_not_ended",
            )
        store.conn.execute(
            "UPDATE bookings SET status = 'no-show', updated_at = ? WHERE code = ?",
            (rc.now_text(), code),
        )
        sync_program_fullness(store, program)
        store.audit(actor, "booking.no_show", "booking", code, {"program": program["code"]})
        return get_booking(store, code)
