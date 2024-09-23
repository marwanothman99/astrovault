"""Time allocation: awarding telescope time to accepted proposals.

Only accepted proposals receive time, only from telescopes that are not
decommissioned, and the sum of awarded (not declined or expired) minutes may
never exceed the proposal's requested minutes. All arithmetic is integer
minutes — hours enter as decimal text parsed exactly, so there is no float
comparison and no epsilon anywhere. The sum is re-read inside the write
transaction, so concurrent awards cannot jointly overrun the cap. Declining
or expiring an award frees its minutes for a later award.

An award may charge allocation credits (``charge_credits=True``): the PI's
institution is debited the allocated minutes from its credit account in the
same transaction, refusing the award when the balance is short unless
``allow_unfunded`` records it unfunded instead (nothing debited). Declining
or expiring a charged award refunds the debit exactly once.

Every allocation row carries ``estimated_cost_cents`` priced from the
telescope's hourly rate (round-half-even to the cent) plus the same amount
formatted as ``estimated_cost``; a rate of 0 means not charged.
"""

from __future__ import annotations

from astrovault import credits
from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import ALLOCATION_STATUSES, ALLOCATION_TRANSITIONS
from astrovault.errors import ConflictError, NotFoundError, StateError
from astrovault.notification_events import notify_allocation_awarded
from astrovault.store import Row, Store
from astrovault.telescopes import require_live_telescope

MAX_ALLOCATED_MINUTES = 100_000 * 60


def with_cost(row: Row) -> Row:
    """Attach exact estimated cost fields to a row carrying minutes + rate."""
    minutes = int(row.get("allocated_minutes") or row.get("duration_minutes") or 0)
    cents = v.estimated_cost_cents(minutes, int(row["hourly_rate_cents"]))
    row["estimated_cost_cents"] = cents
    row["estimated_cost"] = v.format_money(cents)
    row["charge_unfunded"] = bool(row.get("charge_unfunded"))
    row["credit_refunded"] = bool(row.get("credit_refunded"))
    return row


def award_allocation(
    store: Store,
    *,
    actor: str,
    proposal_code: str,
    telescope_code: str,
    allocated_hours: str | int,
    charge_credits: bool = False,
    allow_unfunded: bool = False,
) -> Row:
    actor = v.require_actor(actor)
    proposal_code = v.require_code(proposal_code, "proposal_code")
    telescope_code = v.require_code(telescope_code, "telescope_code")
    allocated_minutes = v.require_int(
        v.parse_hours_to_minutes(allocated_hours, "allocated_hours"),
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
        require_live_telescope(store, telescope_code)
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
        allocation_id = rc.insert_row(
            store,
            "allocations",
            {
                "proposal_code": proposal_code,
                "telescope_code": telescope_code,
                "allocated_minutes": allocated_minutes,
                "status": "awarded",
            },
        )
        detail: dict[str, object] = {"telescope": telescope_code, "minutes": allocated_minutes}
        if charge_credits:
            detail.update(
                _charge_award(
                    store,
                    actor=actor,
                    proposal=proposal,
                    allocation_id=allocation_id,
                    minutes=allocated_minutes,
                    allow_unfunded=allow_unfunded,
                )
            )
        notification = notify_allocation_awarded(
            store,
            proposal,
            allocation_id=allocation_id,
            telescope_code=telescope_code,
            allocated_minutes=allocated_minutes,
        )
        detail["notification_id"] = notification["id"]
        detail["notification_status"] = notification["status"]
        store.audit(actor, "allocation.award", "proposal", proposal_code, detail)
        return fetch_allocation(store, allocation_id)


def _charge_award(
    store: Store,
    *,
    actor: str,
    proposal: Row,
    allocation_id: int,
    minutes: int,
    allow_unfunded: bool,
) -> dict[str, object]:
    """Debit the PI institution's credits for one award (inside its txn)."""
    pi = store.fetch("investigators", str(proposal["pi_code"]), "investigator")
    institution_code = str(pi["institution_code"])
    charged, unfunded = credits.charge_allocation(
        store,
        actor=actor,
        institution_code=institution_code,
        minutes=minutes,
        reference=f"allocation:{allocation_id}",
        allow_unfunded=allow_unfunded,
    )
    rc.update_row(
        store,
        "allocations",
        allocation_id,
        {
            "credit_institution_code": institution_code,
            "charged_minutes": charged,
            "charge_unfunded": int(unfunded),
        },
    )
    return {
        "credit_institution": institution_code,
        "charged_minutes": charged,
        "charge_unfunded": unfunded,
    }


def list_allocations(
    store: Store,
    *,
    proposal_code: str | None = None,
    telescope_code: str | None = None,
    status: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    if proposal_code is not None:
        store.fetch("proposals", v.require_code(proposal_code, "proposal_code"), "proposal")
    rows, total = rc.paged_rows(
        store,
        select="a.*, t.hourly_rate_cents",
        from_sql="FROM allocations a JOIN telescopes t ON t.code = a.telescope_code",
        where=(
            "WHERE (:proposal IS NULL OR a.proposal_code = :proposal) "
            "AND (:telescope IS NULL OR a.telescope_code = :telescope) "
            "AND (:status IS NULL OR a.status = :status)"
        ),
        params={
            "proposal": v.optional_code(proposal_code, "proposal_code"),
            "telescope": v.optional_code(telescope_code, "telescope_code"),
            "status": v.optional_choice(status, ALLOCATION_STATUSES, "status"),
        },
        order_by="a.id",
        limit=limit,
        offset=offset,
    )
    return [with_cost(row) for row in rows], total


def decline_allocation(store: Store, *, actor: str, allocation_id: int) -> Row:
    return _set_allocation_status(
        store, actor=actor, allocation_id=allocation_id, status="declined"
    )


def expire_allocation(store: Store, *, actor: str, allocation_id: int) -> Row:
    return _set_allocation_status(store, actor=actor, allocation_id=allocation_id, status="expired")


def _set_allocation_status(store: Store, *, actor: str, allocation_id: int, status: str) -> Row:
    actor = v.require_actor(actor)
    allocation_id = v.require_int(allocation_id, "allocation_id", minimum=1, maximum=10**12)
    with store.transaction():
        allocation = fetch_allocation(store, allocation_id)
        rc.check_transition(str(allocation["status"]), status, ALLOCATION_TRANSITIONS, "allocation")
        refunded = _refund_award(store, actor=actor, allocation=allocation)
        rc.update_row(
            store,
            "allocations",
            allocation_id,
            {
                "status": status,
                "credit_refunded": int(refunded or bool(allocation["credit_refunded"])),
            },
        )
        store.audit(
            actor,
            f"allocation.{status}",
            "proposal",
            str(allocation["proposal_code"]),
            {
                "allocation": allocation_id,
                "minutes": allocation["allocated_minutes"],
                "credit_refunded_minutes": int(allocation["charged_minutes"]) if refunded else 0,
            },
        )
        return fetch_allocation(store, allocation_id)


def _refund_award(store: Store, *, actor: str, allocation: Row) -> bool:
    """Refund a charged award's debit once; unfunded awards refund nothing."""
    charged = int(allocation["charged_minutes"])
    if charged <= 0 or allocation["credit_refunded"]:
        return False
    credits.refund_allocation(
        store,
        actor=actor,
        institution_code=str(allocation["credit_institution_code"]),
        minutes=charged,
        reference=f"allocation:{allocation['id']}",
    )
    return True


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


def require_allocation_telescope(allocation: Row, telescope_code: str) -> None:
    """Refuse booking/scheduling an allocation against another telescope."""
    if allocation["telescope_code"] != telescope_code:
        raise ConflictError(
            f"allocation {allocation['id']} is for telescope "
            f"{allocation['telescope_code']}, not {telescope_code}",
            code="allocation_telescope_mismatch",
        )
