"""Time allocation: awarding telescope hours to accepted proposals.

Only accepted proposals receive time, only from telescopes that are not
decommissioned, and the sum of awarded (not declined or expired) hours may
never exceed the proposal's requested hours. The sum is re-read inside the
write transaction, so concurrent awards cannot jointly overrun the cap.
Declining or expiring an award frees its hours for a later award.
"""

from __future__ import annotations

from astrovault.declarations import ALLOCATION_STATUSES, ALLOCATION_TRANSITIONS
from astrovault.errors import ConflictError, NotFoundError, StateError
from astrovault.registry_common import check_transition, now_text, page_bounds
from astrovault.store import Row, Store
from astrovault.validation import (
    require_actor,
    require_choice,
    require_code,
    require_float,
    require_int,
)

MAX_ALLOCATED_HOURS = 100_000.0
_EPSILON = 1e-9


def award_allocation(
    store: Store,
    *,
    actor: str,
    proposal_code: str,
    telescope_code: str,
    allocated_hours: float,
) -> Row:
    actor = require_actor(actor)
    proposal_code = require_code(proposal_code, "proposal_code")
    telescope_code = require_code(telescope_code, "telescope_code")
    allocated_hours = require_float(
        allocated_hours, "allocated_hours", minimum=0.01, maximum=MAX_ALLOCATED_HOURS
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
            "SELECT COALESCE(SUM(allocated_hours), 0) AS total FROM allocations "
            "WHERE proposal_code = ? AND status = 'awarded'",
            (proposal_code,),
        )
        already = float(awarded["total"]) if awarded else 0.0
        requested = float(proposal["requested_hours"])
        if already + allocated_hours > requested + _EPSILON:
            raise ConflictError(
                f"awarding {allocated_hours}h would bring {proposal_code} to "
                f"{already + allocated_hours}h, over its requested {requested}h "
                f"({already}h already awarded)",
                code="allocation_exceeds_requested",
            )
        stamp = now_text()
        cursor = store.conn.execute(
            "INSERT INTO allocations(proposal_code, telescope_code, allocated_hours, "
            "status, created_at, updated_at) VALUES (?, ?, ?, 'awarded', ?, ?)",
            (proposal_code, telescope_code, allocated_hours, stamp, stamp),
        )
        store.audit(
            actor,
            "allocation.award",
            "proposal",
            proposal_code,
            {"telescope": telescope_code, "hours": allocated_hours},
        )
        return _fetch_allocation(store, int(cursor.lastrowid or 0))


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
        "WHERE (:proposal IS NULL OR proposal_code = :proposal) "
        "AND (:telescope IS NULL OR telescope_code = :telescope) "
        "AND (:status IS NULL OR status = :status)"
    )
    params: dict[str, object] = {
        "proposal": proposal_code,
        "telescope": telescope_code,
        "status": status,
    }
    count = store.conn.execute(
        f"SELECT COUNT(*) AS n FROM allocations {where}",  # noqa: S608
        params,
    ).fetchone()
    rows = [
        dict(row)
        for row in store.conn.execute(
            f"SELECT * FROM allocations {where} ORDER BY id LIMIT :limit OFFSET :offset",  # noqa: S608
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
        allocation = _fetch_allocation(store, allocation_id)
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
            {"allocation": allocation_id, "hours": allocation["allocated_hours"]},
        )
        return _fetch_allocation(store, allocation_id)


def _fetch_allocation(store: Store, allocation_id: int) -> Row:
    row = store.query_one("SELECT * FROM allocations WHERE id = ?", (allocation_id,))
    if row is None:
        raise NotFoundError(f"allocation not found: {allocation_id}", code="allocation_not_found")
    return row
