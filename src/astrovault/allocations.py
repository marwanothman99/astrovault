"""Time allocation: awarding telescope time to accepted proposals.

Only accepted proposals receive time, only from telescopes that are not
decommissioned, and the sum of awarded (not declined or expired) minutes may
never exceed the proposal's requested minutes. All arithmetic is integer
minutes — hours enter as decimal text parsed exactly, so there is no float
comparison and no epsilon anywhere. The sum is re-read inside the write
transaction, so concurrent awards cannot jointly overrun the cap. Declining
or expiring an award frees its minutes for a later award.

Every allocation row carries ``estimated_cost_cents`` priced from the
telescope's hourly rate (round-half-even to the cent) plus the same amount
formatted as ``estimated_cost``; a rate of 0 means not charged.
"""

from __future__ import annotations

from astrovault.declarations import ALLOCATION_STATUSES, ALLOCATION_TRANSITIONS
from astrovault.errors import ConflictError, NotFoundError, StateError
from astrovault.registry_common import check_transition, now_text, page_bounds
from astrovault.store import Row, Store
from astrovault.validation import (
    estimated_cost_cents,
    format_money,
    parse_hours_to_minutes,
    require_actor,
    require_choice,
    require_code,
    require_int,
)

MAX_ALLOCATED_MINUTES = 100_000 * 60


def with_cost(row: Row) -> Row:
    """Attach exact estimated cost fields to a row carrying minutes + rate."""
    minutes = int(row.get("allocated_minutes") or row.get("duration_minutes") or 0)
    cents = estimated_cost_cents(minutes, int(row["hourly_rate_cents"]))
    row["estimated_cost_cents"] = cents
    row["estimated_cost"] = format_money(cents)
    return row


def award_allocation(
    store: Store,
    *,
    actor: str,
    proposal_code: str,
    telescope_code: str,
    allocated_hours: str | int,
) -> Row:
    actor = require_actor(actor)
    proposal_code = require_code(proposal_code, "proposal_code")
    telescope_code = require_code(telescope_code, "telescope_code")
    allocated_minutes = require_int(
        parse_hours_to_minutes(allocated_hours, "allocated_hours"),
        "allocated_minutes",
        minimum=1,
        maximum=MAX_ALLOCATED_MINUTES,
    )
    with store.transaction():
        proposal = store.fetch("proposals", proposal_code, "proposal")
        if proposal["status"] != "accepted":
            raise StateError(
                f"proposal {proposal_code} is {proposal['status']}; "
                "only accepted proposals receive time",
                code="proposal_not_accepted",
            )
        telescope = store.fetch("telescopes", telescope_code, "telescope")
        if telescope["status"] == "decommissioned":
            raise ConflictError(
                f"telescope {telescope_code} is decommissioned",
                code="telescope_decommissioned",
            )
        awarded = store.query_one(
            "SELECT COALESCE(SUM(allocated_minutes), 0) AS total FROM allocations "
            "WHERE proposal_code = ? AND status = 'awarded'",
            (proposal_code,),
        )
        already = int(awarded["total"]) if awarded else 0
        requested = int(proposal["requested_minutes"])
        if already + allocated_minutes > requested:
            raise ConflictError(
                f"awarding {allocated_minutes} minutes would bring {proposal_code} to "
                f"{already + allocated_minutes} minutes, over its requested "
                f"{requested} minutes ({already} already awarded)",
                code="allocation_exceeds_requested",
            )
        stamp = now_text()
        cursor = store.conn.execute(
            "INSERT INTO allocations(proposal_code, telescope_code, allocated_minutes, "
            "status, created_at, updated_at) VALUES (?, ?, ?, 'awarded', ?, ?)",
            (proposal_code, telescope_code, allocated_minutes, stamp, stamp),
        )
        store.audit(
            actor,
            "allocation.award",
            "proposal",
            proposal_code,
            {"telescope": telescope_code, "minutes": allocated_minutes},
        )
        return fetch_allocation(store, int(cursor.lastrowid or 0))


def list_allocations(
    store: Store,
    *,
    proposal_code: str | None = None,
    telescope_code: str | None = None,
    status: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    if status is not None:
        status = require_choice(status, ALLOCATION_STATUSES, "status")
    if proposal_code is not None:
        proposal_code = require_code(proposal_code, "proposal_code")
        store.fetch("proposals", proposal_code, "proposal")
    if telescope_code is not None:
        telescope_code = require_code(telescope_code, "telescope_code")
    limit, offset = page_bounds(limit, offset)
    where = (
        "WHERE (:proposal IS NULL OR a.proposal_code = :proposal) "
        "AND (:telescope IS NULL OR a.telescope_code = :telescope) "
        "AND (:status IS NULL OR a.status = :status)"
    )
    params: dict[str, object] = {
        "proposal": proposal_code,
        "telescope": telescope_code,
        "status": status,
    }
    count = store.conn.execute(
        f"SELECT COUNT(*) AS n FROM allocations a {where}",  # noqa: S608
        params,
    ).fetchone()
    rows = [
        with_cost(dict(row))
        for row in store.conn.execute(
            "SELECT a.*, t.hourly_rate_cents FROM allocations a "  # noqa: S608
            f"JOIN telescopes t ON t.code = a.telescope_code {where} "
            "ORDER BY a.id LIMIT :limit OFFSET :offset",
            {**params, "limit": limit, "offset": offset},
        ).fetchall()
    ]
    return rows, int(count["n"])


def decline_allocation(store: Store, *, actor: str, allocation_id: int) -> Row:
    return _set_allocation_status(
        store, actor=actor, allocation_id=allocation_id, status="declined"
    )


def expire_allocation(store: Store, *, actor: str, allocation_id: int) -> Row:
    return _set_allocation_status(store, actor=actor, allocation_id=allocation_id, status="expired")


def _set_allocation_status(store: Store, *, actor: str, allocation_id: int, status: str) -> Row:
    actor = require_actor(actor)
    allocation_id = require_int(allocation_id, "allocation_id", minimum=1, maximum=10**12)
    with store.transaction():
        allocation = fetch_allocation(store, allocation_id)
        check_transition(str(allocation["status"]), status, ALLOCATION_TRANSITIONS, "allocation")
        store.conn.execute(
            "UPDATE allocations SET status = ?, updated_at = ? WHERE id = ?",
            (status, now_text(), allocation_id),
        )
        store.audit(
            actor,
            f"allocation.{status}",
            "proposal",
            str(allocation["proposal_code"]),
            {"allocation": allocation_id, "minutes": allocation["allocated_minutes"]},
        )
        return fetch_allocation(store, allocation_id)


def fetch_allocation(store: Store, allocation_id: int) -> Row:
    """One allocation with its telescope rate and estimated cost, or NotFound."""
    row = store.query_one(
        "SELECT a.*, t.hourly_rate_cents FROM allocations a "
        "JOIN telescopes t ON t.code = a.telescope_code WHERE a.id = ?",
        (allocation_id,),
    )
    if row is None:
        raise NotFoundError(f"allocation not found: {allocation_id}", code="allocation_not_found")
    return with_cost(row)
