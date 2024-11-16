"""Shift swap requests: hand a scheduled shift to another staff member.

The requester must be the shift's current holder. Approval is segregated:
the deciding audit actor must differ from the requesting staff code (the
actor-to-staff mapping is documented in SECURITY.md), so nobody approves
their own swap. Approval rechecks everything against current state —
shift still scheduled, replacement still active, length, certification,
overlap, and rest — and reassigns the shift in the same transaction.
Requesting does not pre-check the replacement's roster: a swap may be
requested before the replacement's conflicting shift is cancelled, and
approval is the authoritative gate. Rejection requires a reason and the
same segregation; only the requester may cancel their own request.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import shifts as shift_domain
from astrovault import staff as staff_domain
from astrovault import validation as v
from astrovault.declarations import SWAP_STATUSES
from astrovault.errors import conflict, denied, refuse, state
from astrovault.registry_shapes import getter, insert_audited, lister
from astrovault.store import Row, Store


def request_swap(
    store: Store,
    *,
    actor: str,
    code: str,
    shift_code: str,
    requested_by: str,
    replacement_staff_code: str,
    reason: str = "",
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    shift_code = v.require_code(shift_code, "shift_code")
    requested_by = v.require_code(requested_by, "requested_by")
    replacement_staff_code = v.require_code(replacement_staff_code, "replacement_staff_code")
    if replacement_staff_code == requested_by:
        raise refuse("swap_same_staff", "replacement staff member must differ from the requester")
    values = rc.coded_values(
        code,
        "pending",
        shift_code=shift_code,
        requested_by=requested_by,
        replacement_staff_code=replacement_staff_code,
        reason=v.optional_text(reason, "reason"),
    )
    with store.transaction():
        rc.ensure_absent(store, "swap_requests", code, "swap_request")
        shift = store.fetch("shifts", shift_code, "shift")
        if shift["status"] != "scheduled":
            raise state(
                "shift_not_swappable",
                f"shift {shift_code} is {shift['status']}; only scheduled shifts can be swapped",
            )
        if shift["staff_code"] != requested_by:
            raise conflict(
                "swap_requester_mismatch",
                f"shift {shift_code} is held by {shift['staff_code']}, not {requested_by}; "
                "only the holder may request a swap",
            )
        staff_domain.require_active_staff(store, replacement_staff_code)
        pending = store.query_one(
            "SELECT code FROM swap_requests WHERE shift_code = ? AND status = 'pending'",
            (shift_code,),
        )
        if pending is not None:
            raise conflict(
                "swap_already_pending",
                f"shift {shift_code} already has pending swap request {pending['code']}",
            )
        return insert_audited(
            store,
            "swap_requests",
            "swap_request",
            values,
            actor,
            {"from": requested_by},
            shift=shift_code,
            to=replacement_staff_code,
        )


get_swap = getter("swap_requests", "swap_request")

list_swaps = lister(
    "swap_requests",
    SWAP_STATUSES,
    ("code", "reason"),
    filters=(("shift_code", None), ("requested_by", None), ("replacement_staff_code", None)),
)


def _pending_swap(store: Store, code: str) -> Row:
    swap = store.fetch("swap_requests", code, "swap_request")
    if swap["status"] != "pending":
        raise state(
            "swap_not_pending",
            f"swap request {code} is {swap['status']}; only pending requests can be decided",
        )
    return swap


def _require_segregated(actor: str, swap: Row) -> None:
    if actor == swap["requested_by"]:
        raise denied(
            "swap_segregation",
            f"actor {actor} requested swap {swap['code']} and cannot decide it; "
            "a different actor must approve or reject",
        )


def approve_swap(store: Store, *, actor: str, code: str) -> Row:
    actor, code = v.require_actor_code(actor, code)
    with store.transaction():
        swap = _pending_swap(store, code)
        _require_segregated(actor, swap)
        shift = store.fetch("shifts", str(swap["shift_code"]), "shift")
        if shift["status"] != "scheduled":
            raise state(
                "shift_not_swappable",
                f"shift {shift['code']} is {shift['status']}; it can no longer be swapped",
            )
        if shift["staff_code"] != swap["requested_by"]:
            raise conflict(
                "swap_requester_mismatch",
                f"shift {shift['code']} is now held by {shift['staff_code']}, "
                f"not requester {swap['requested_by']}",
            )
        replacement = staff_domain.require_active_staff(store, str(swap["replacement_staff_code"]))
        starts = v.parse_datetime(str(shift["starts_at"]), "starts_at")
        ends = v.parse_datetime(str(shift["ends_at"]), "ends_at")
        shift_domain.check_shift_eligibility(
            store,
            replacement,
            starts,
            ends,
            int((ends - starts).total_seconds()) // 60,
            str(shift["required_certification"]) if shift["required_certification"] else None,
            exclude_shift_code=str(shift["code"]),
        )
        rc.update_row(
            store, "shifts", shift["code"], {"staff_code": swap["replacement_staff_code"]}
        )
        rc.update_row(
            store,
            "swap_requests",
            code,
            {"status": "approved", "decided_by": actor, "decided_at": rc.now_text()},
        )
        store.audit(
            actor,
            "shift.reassign",
            "shift",
            str(shift["code"]),
            **{"from": swap["requested_by"]},
            to=swap["replacement_staff_code"],
            swap=code,
        )
        store.audit(
            actor,
            "swap_request.approve",
            "swap_request",
            code,
            shift=swap["shift_code"],
            to=swap["replacement_staff_code"],
        )
        return get_swap(store, code)


def reject_swap(store: Store, *, actor: str, code: str, reason: str) -> Row:
    actor, code = v.require_actor_code(actor, code)
    reason = v.require_text(reason, "reason")
    with store.transaction():
        swap = _pending_swap(store, code)
        _require_segregated(actor, swap)
        rc.update_row(
            store,
            "swap_requests",
            code,
            {
                "status": "rejected",
                "rejection_reason": reason,
                "decided_by": actor,
                "decided_at": rc.now_text(),
            },
        )
        store.audit(actor, "swap_request.reject", "swap_request", code, reason=reason)
        return get_swap(store, code)


def cancel_swap(store: Store, *, actor: str, code: str) -> Row:
    actor, code = v.require_actor_code(actor, code)
    with store.transaction():
        swap = _pending_swap(store, code)
        if actor != swap["requested_by"]:
            raise denied(
                "swap_cancel_forbidden",
                f"only requester {swap['requested_by']} may cancel swap {code}",
            )
        rc.update_row(
            store,
            "swap_requests",
            code,
            {"status": "cancelled", "decided_by": actor, "decided_at": rc.now_text()},
        )
        store.audit(actor, "swap_request.cancel", "swap_request", code)
        return get_swap(store, code)
