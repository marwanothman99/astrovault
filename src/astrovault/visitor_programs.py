"""Visitor and public programs: scheduled public events at a site.

A program is created as a draft, opened for bookings, and ends completed
or cancelled. ``full`` is a stored status maintained by the booking rules
(confirmed plus checked-in party sizes reaching capacity), never a status
an operator picks by hand: the declared manual transitions exclude it, and
:func:`sync_program_fullness` is the one place that moves a program between
``open`` and ``full`` as seats fill and free.

Completing a program requires its end to have passed, or an explicit
override reason recorded in the audit trail; still-confirmed bookings
become no-shows and waitlisted bookings are cancelled. Cancelling a
program cancels its confirmed and waitlisted bookings in the same
transaction, refunding confirmed amounts in full (``refund_cents``);
checked-in and no-show bookings already happened and are left as history.
Ticket money is integer cents parsed exactly from decimal text.
"""

from __future__ import annotations

from datetime import datetime

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_operations as vo
from astrovault.errors import conflict, state
from astrovault.registry_shapes import inserter, read_shapes
from astrovault.registry_status import check_transition
from astrovault.registry_write import coded_values, now_text, update_row
from astrovault.sites import require_live_site
from astrovault.store import Row, Store
from astrovault.validation_dates import format_datetime, parse_datetime, parse_time_window, utc_now

MAX_PROGRAM_MINUTES = 7 * 24 * 60
MAX_CAPACITY = 100_000


def decorate_program(row: Row) -> Row:
    """Attach the formatted ticket price beside its exact cents."""
    row["ticket_price"] = vn.format_money(int(row["ticket_price_cents"]))
    return row


_insert = inserter("visitor_programs", "program", enrich=decorate_program)


def create_program(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    site_code: str,
    kind: str,
    capacity: int,
    starts_at: str,
    ends_at: str,
    ticket_price: str | None = None,
    ticket_price_cents: int | None = None,
    guide_code: str | None = None,
    description: str = "",
) -> Row:
    actor, code = vt.require_actor_code(actor, code)
    site_code = vt.require_code(site_code, "site_code")
    guide_code = vt.optional_code(guide_code, "guide_code")
    starts, ends, _minutes = parse_time_window(
        starts_at, ends_at, max_minutes=MAX_PROGRAM_MINUTES, noun="visitor program"
    )
    price_cents = vn.require_int(
        vn.resolve_exact_unit(
            ticket_price, ticket_price_cents, vn.parse_money_cents, "ticket_price", default=0
        ),
        "ticket_price_cents",
        minimum=0,
        maximum=10**12,
    )
    values = coded_values(
        code,
        status="draft",
        name=vt.require_text(name, "name"),
        site_code=site_code,
        kind=vt.require_choice(kind, vo.PROGRAM_KINDS, "kind"),
        starts_at=format_datetime(starts),
        ends_at=format_datetime(ends),
        capacity=vn.require_int(capacity, "capacity", minimum=1, maximum=MAX_CAPACITY),
        ticket_price_cents=price_cents,
        guide_code=guide_code,
        description=vt.optional_text(description, "description"),
    )
    with store.transaction():
        require_live_site(store, site_code, "it hosts no visitor programs")
        if guide_code is not None:
            guide = store.fetch("investigators", guide_code, "investigator")
            if guide["status"] != "active":
                raise conflict(
                    "guide_not_active",
                    f"guide {guide_code} is {guide['status']}; guides must be active",
                )
        return _insert(
            store, values, actor, site=site_code, kind=values["kind"], capacity=values["capacity"]
        )


get_program, list_programs = read_shapes(
    "visitor_programs",
    "program",
    vo.PROGRAM_STATUSES,
    ("code", "name"),
    filters=(("site_code", None), ("kind", vo.PROGRAM_KINDS), ("guide_code", None)),
    enrich=decorate_program,
)


def seated_seats(store: Store, program_code: str) -> int:
    """Party sizes currently occupying seats (confirmed plus checked-in)."""
    row = store.query_one(
        "SELECT COALESCE(SUM(party_size), 0) AS seats FROM bookings "
        "WHERE program_code = ? AND status IN (?, ?)",
        (program_code, *vo.BOOKING_SEATED_STATUSES),
    )
    return int(row["seats"]) if row else 0


def sync_program_fullness(store: Store, program: Row) -> str:
    """Move an open/full program to match its seated count; return status.

    Called inside the booking transaction after seats change, so the stored
    status can never disagree with the bookings that produced it.
    """
    status = str(program["status"])
    if status not in ("open", "full"):
        return status
    full = seated_seats(store, str(program["code"])) >= int(program["capacity"])
    target = "full" if full else "open"
    if target != status:
        update_row(store, "visitor_programs", program["code"], status=target)
    return target


def set_program_status(
    store: Store,
    *,
    actor: str,
    code: str,
    status: str,
    at: str | None = None,
    override_reason: str = "",
) -> Row:
    """Open, complete, or cancel a program (``full`` is system-maintained)."""
    actor, code = vt.require_actor_code(actor, code)
    status = vt.require_choice(status, vo.PROGRAM_STATUSES, "status")
    moment = parse_datetime(at, "at") if at else utc_now()
    reason = vt.optional_text(override_reason, "override_reason", max_length=500)
    with store.transaction():
        program = store.fetch("visitor_programs", code, "program")
        if status == "full":
            raise state(
                "program_full_is_derived",
                "full is maintained by the booking rules and cannot be set by hand",
            )
        check_transition(str(program["status"]), status, vo.PROGRAM_TRANSITIONS, "program")
        detail: dict[str, object] = {"from": program["status"], "to": status}
        extra: dict[str, int] = {}
        if status == "completed":
            extra = _complete_bookings(store, program, moment, reason)
        elif status == "cancelled":
            extra = _cancel_bookings(store, program)
        detail.update(extra)
        if reason:
            detail["override_reason"] = reason
        update_row(store, "visitor_programs", code, status=status)
        store.audit_action(actor, "program.status", code, detail)
        result = get_program(store, code)
        result.update(extra)
        return result


def _booking_counts(store: Store, program_code: str) -> dict[str, int]:
    rows = store.query(
        "SELECT status, COUNT(*) AS n FROM bookings WHERE program_code = ? GROUP BY status",
        (program_code,),
    )
    return {str(row["status"]): int(row["n"]) for row in rows}


def _complete_bookings(store: Store, program: Row, moment: datetime, reason: str) -> dict[str, int]:
    ends = parse_datetime(str(program["ends_at"]), "ends_at")
    if moment < ends and not reason:
        raise state(
            "program_not_ended",
            f"program {program['code']} ends at {program['ends_at']}; completing it "
            "early requires an override reason",
        )
    counts = _booking_counts(store, str(program["code"]))
    store.conn.execute(
        "UPDATE bookings SET status = 'no-show', updated_at = ? "
        "WHERE program_code = ? AND status = 'confirmed'",
        (now_text(), program["code"]),
    )
    store.conn.execute(
        "UPDATE bookings SET status = 'cancelled', updated_at = ? "
        "WHERE program_code = ? AND status = 'waitlisted'",
        (now_text(), program["code"]),
    )
    return {
        "bookings_no_show": counts.get("confirmed", 0),
        "bookings_cancelled": counts.get("waitlisted", 0),
    }


def _cancel_bookings(store: Store, program: Row) -> dict[str, int]:
    counts = _booking_counts(store, str(program["code"]))
    refund = store.query_one(
        "SELECT COALESCE(SUM(amount_cents - refund_cents), 0) AS cents FROM bookings "
        "WHERE program_code = ? AND status = 'confirmed'",
        (program["code"],),
    )
    store.conn.execute(
        "UPDATE bookings SET status = 'cancelled', "
        "refund_cents = CASE WHEN status = 'confirmed' THEN amount_cents "
        "ELSE refund_cents END, updated_at = ? "
        "WHERE program_code = ? AND status IN ('confirmed', 'waitlisted')",
        (now_text(), program["code"]),
    )
    return {
        "bookings_cancelled": counts.get("confirmed", 0) + counts.get("waitlisted", 0),
        "refunded_cents": int(refund["cents"]) if refund else 0,
    }


def program_report(store: Store, code: str) -> dict[str, object]:
    """Capacity, per-status booking/party totals, revenue, and refunds.

    One set-based aggregate: revenue is the amounts of bookings that held
    seats or no-showed, minus their refunds; ``refunded_cents`` totals every
    refund recorded on the program, including cancelled bookings.
    """
    program = get_program(store, code)
    # One literal aggregate pair per declared booking status, in
    # BOOKING_STATUSES order (n_0/p_0 confirmed, n_1/p_1 waitlisted,
    # n_2/p_2 cancelled, n_3/p_3 checked-in, n_4/p_4 no-show).
    row = store.query_one(
        "SELECT SUM(CASE WHEN status = 'confirmed' THEN 1 ELSE 0 END) AS n_0, "
        "SUM(CASE WHEN status = 'confirmed' THEN party_size ELSE 0 END) AS p_0, "
        "SUM(CASE WHEN status = 'waitlisted' THEN 1 ELSE 0 END) AS n_1, "
        "SUM(CASE WHEN status = 'waitlisted' THEN party_size ELSE 0 END) AS p_1, "
        "SUM(CASE WHEN status = 'cancelled' THEN 1 ELSE 0 END) AS n_2, "
        "SUM(CASE WHEN status = 'cancelled' THEN party_size ELSE 0 END) AS p_2, "
        "SUM(CASE WHEN status = 'checked-in' THEN 1 ELSE 0 END) AS n_3, "
        "SUM(CASE WHEN status = 'checked-in' THEN party_size ELSE 0 END) AS p_3, "
        "SUM(CASE WHEN status = 'no-show' THEN 1 ELSE 0 END) AS n_4, "
        "SUM(CASE WHEN status = 'no-show' THEN party_size ELSE 0 END) AS p_4, "
        "COALESCE(SUM(CASE WHEN status IN ('confirmed', 'checked-in', 'no-show') "
        "THEN amount_cents - refund_cents ELSE 0 END), 0) AS revenue_cents, "
        "COALESCE(SUM(refund_cents), 0) AS refunded_cents "
        "FROM bookings WHERE program_code = ?",
        (program["code"],),
    )
    assert row is not None  # noqa: S101 - aggregate without GROUP BY always returns a row
    by_status = {
        status: {"bookings": int(row[f"n_{index}"] or 0), "party_size": int(row[f"p_{index}"] or 0)}
        for index, status in enumerate(vo.BOOKING_STATUSES)
    }
    seats = sum(by_status[status]["party_size"] for status in vo.BOOKING_SEATED_STATUSES)
    revenue = int(row["revenue_cents"])
    refunded = int(row["refunded_cents"])
    return {
        "program_code": program["code"],
        "status": program["status"],
        "capacity": int(program["capacity"]),
        "seated_party_size": seats,
        "seats_available": int(program["capacity"]) - seats,
        "ticket_price_cents": int(program["ticket_price_cents"]),
        "ticket_price": program["ticket_price"],
        "bookings_by_status": by_status,
        "revenue_cents": revenue,
        "revenue": vn.format_money(revenue),
        "refunded_cents": refunded,
        "refunded": vn.format_money(refunded),
    }
