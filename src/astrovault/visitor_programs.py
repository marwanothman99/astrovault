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

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import (
    BOOKING_SEATED_STATUSES,
    BOOKING_STATUSES,
    PROGRAM_KINDS,
    PROGRAM_STATUSES,
    PROGRAM_TRANSITIONS,
)
from astrovault.errors import ConflictError, StateError
from astrovault.store import Row, Store

MAX_PROGRAM_MINUTES = 7 * 24 * 60
MAX_CAPACITY = 100_000


def decorate_program(row: Row) -> Row:
    """Attach the formatted ticket price beside its exact cents."""
    row["ticket_price"] = v.format_money(int(row["ticket_price_cents"]))
    return row


def create_program(
    store: Store,
    *,
    actor: str,
    code: str,
    site_code: str,
    name: str,
    kind: str,
    starts_at: str,
    ends_at: str,
    capacity: int,
    ticket_price: str = "0",
    guide_code: str | None = None,
    description: str = "",
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    site_code = v.require_code(site_code, "site_code")
    guide_code = v.optional_code(guide_code, "guide_code")
    starts, ends, _minutes = v.parse_time_window(
        starts_at, ends_at, max_minutes=MAX_PROGRAM_MINUTES, noun="visitor program"
    )
    price_cents = v.require_int(
        v.parse_money_cents(ticket_price, "ticket_price"),
        "ticket_price_cents",
        minimum=0,
        maximum=10**12,
    )
    values: dict[str, object] = {
        "code": code,
        "site_code": site_code,
        "name": v.require_text(name, "name"),
        "kind": v.require_choice(kind, PROGRAM_KINDS, "kind"),
        "status": "draft",
        "starts_at": v.format_datetime(starts),
        "ends_at": v.format_datetime(ends),
        "capacity": v.require_int(capacity, "capacity", minimum=1, maximum=MAX_CAPACITY),
        "ticket_price_cents": price_cents,
        "guide_code": guide_code,
        "description": v.optional_text(description, "description"),
    }
    with store.transaction():
        rc.ensure_absent(store, "visitor_programs", code, "program")
        site = store.fetch("sites", site_code, "site")
        if site["status"] == "decommissioned":
            raise ConflictError(
                f"site {site_code} is decommissioned; it hosts no visitor programs",
                code="site_decommissioned",
            )
        if guide_code is not None:
            guide = store.fetch("investigators", guide_code, "investigator")
            if guide["status"] != "active":
                raise ConflictError(
                    f"guide {guide_code} is {guide['status']}; guides must be active",
                    code="guide_not_active",
                )
        rc.insert_row(store, "visitor_programs", values)
        store.audit(
            actor,
            "program.create",
            "program",
            code,
            {"site": site_code, "kind": values["kind"], "capacity": values["capacity"]},
        )
        return get_program(store, code)


def get_program(store: Store, code: str) -> Row:
    return decorate_program(store.fetch("visitor_programs", v.require_code(code), "program"))


def list_programs(
    store: Store,
    *,
    site_code: str | None = None,
    kind: str | None = None,
    guide_code: str | None = None,
    page: rc.Page | None = None,
) -> tuple[list[Row], int]:
    rows, total = rc.list_entities(
        store,
        "visitor_programs",
        statuses=PROGRAM_STATUSES,
        search_columns=("code", "name"),
        page=page,
        filters=(
            ("site_code", v.optional_code(site_code, "site_code")),
            ("kind", v.optional_choice(kind, PROGRAM_KINDS, "kind")),
            ("guide_code", v.optional_code(guide_code, "guide_code")),
        ),
    )
    return [decorate_program(row) for row in rows], total


def seated_seats(store: Store, program_code: str) -> int:
    """Party sizes currently occupying seats (confirmed plus checked-in)."""
    placeholders = ", ".join("?" for _ in BOOKING_SEATED_STATUSES)
    row = store.query_one(
        f"SELECT COALESCE(SUM(party_size), 0) AS seats FROM bookings "  # noqa: S608
        f"WHERE program_code = ? AND status IN ({placeholders})",
        (program_code, *BOOKING_SEATED_STATUSES),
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
        store.conn.execute(
            "UPDATE visitor_programs SET status = ?, updated_at = ? WHERE code = ?",
            (target, rc.now_text(), program["code"]),
        )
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
    actor, code = v.require_actor_code(actor, code)
    status = v.require_choice(status, PROGRAM_STATUSES, "status")
    moment = v.parse_datetime(at, "at") if at else v.utc_now()
    reason = v.optional_text(override_reason, "override_reason", max_length=500)
    with store.transaction():
        program = store.fetch("visitor_programs", code, "program")
        if status == "full":
            raise StateError(
                "full is maintained by the booking rules and cannot be set by hand",
                code="program_full_is_derived",
            )
        rc.check_transition(str(program["status"]), status, PROGRAM_TRANSITIONS, "program")
        detail: dict[str, object] = {"from": program["status"], "to": status}
        extra: dict[str, int] = {}
        if status == "completed":
            extra = _complete_bookings(store, program, moment, reason)
        elif status == "cancelled":
            extra = _cancel_bookings(store, program)
        detail.update(extra)
        if reason:
            detail["override_reason"] = reason
        store.conn.execute(
            "UPDATE visitor_programs SET status = ?, updated_at = ? WHERE code = ?",
            (status, rc.now_text(), code),
        )
        store.audit(actor, "program.status", "program", code, detail)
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
    ends = v.parse_datetime(str(program["ends_at"]), "ends_at")
    if moment < ends and not reason:
        raise StateError(
            f"program {program['code']} ends at {program['ends_at']}; completing it "
            "early requires an override reason",
            code="program_not_ended",
        )
    counts = _booking_counts(store, str(program["code"]))
    store.conn.execute(
        "UPDATE bookings SET status = 'no-show', updated_at = ? "
        "WHERE program_code = ? AND status = 'confirmed'",
        (rc.now_text(), program["code"]),
    )
    store.conn.execute(
        "UPDATE bookings SET status = 'cancelled', updated_at = ? "
        "WHERE program_code = ? AND status = 'waitlisted'",
        (rc.now_text(), program["code"]),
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
        (rc.now_text(), program["code"]),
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
    columns = ", ".join(
        f"SUM(CASE WHEN status = '{status}' THEN 1 ELSE 0 END) AS n_{index}, "
        f"SUM(CASE WHEN status = '{status}' THEN party_size ELSE 0 END) AS p_{index}"
        for index, status in enumerate(BOOKING_STATUSES)
    )
    row = store.query_one(
        f"SELECT {columns}, "  # noqa: S608 - static status vocabulary only
        "COALESCE(SUM(CASE WHEN status IN ('confirmed', 'checked-in', 'no-show') "
        "THEN amount_cents - refund_cents ELSE 0 END), 0) AS revenue_cents, "
        "COALESCE(SUM(refund_cents), 0) AS refunded_cents "
        "FROM bookings WHERE program_code = ?",
        (program["code"],),
    )
    assert row is not None  # noqa: S101 - aggregate without GROUP BY always returns a row
    by_status = {
        status: {
            "bookings": int(row[f"n_{index}"] or 0),
            "party_size": int(row[f"p_{index}"] or 0),
        }
        for index, status in enumerate(BOOKING_STATUSES)
    }
    seats = sum(by_status[status]["party_size"] for status in BOOKING_SEATED_STATUSES)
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
        "revenue": v.format_money(revenue),
        "refunded_cents": refunded,
        "refunded": v.format_money(refunded),
    }
