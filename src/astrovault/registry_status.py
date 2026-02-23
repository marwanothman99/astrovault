"""Lifecycle transitions for code-keyed registry entities.

Split from ``registry_common`` at the lifecycle seam: one checked,
audited status move behind every entity's status command, with an
optional guard that re-reads related state inside the write
transaction and vetoes with a typed error (live child records, a
retired parent instrument, and the like).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from astrovault import validation_text as vt
from astrovault.errors import state
from astrovault.registry_write import apply_update, update_row
from astrovault.store import Row, Store

# A guard re-reads related state inside the write transaction and raises a
# typed error to veto a status change (for example, live child records).
StatusGuard = Callable[[Store, Row, str], None]


def check_transition(
    current: str, target: str, transitions: dict[str, tuple[str, ...]], label: str
) -> None:
    if target == current:
        raise state("already_in_state", f"{label} is already {current}")
    if target not in transitions.get(current, ()):
        raise state("invalid_transition", f"{label} cannot move from {current} to {target}")


# A transition check runs inside the write transaction after the
# lifecycle check; it may veto with a typed error and returns extra
# column values and audit detail merged into the write.
TransitionCheck = Callable[[Row, str], tuple[Mapping[str, object], Mapping[str, object]]]


def transition(
    store: Store,
    *,
    table: str,
    label: str,
    actor: str,
    code: str,
    target: str,
    transitions: dict[str, tuple[str, ...]],
    noun: str,
    values: Mapping[str, object] | None = None,
    action: str | None = None,
    detail: Mapping[str, object] | None = None,
    check: TransitionCheck | None = None,
) -> Row:
    """One lifecycle transition with its checks, atomically audited.

    The shared shape behind milestone submit/accept/return, in-kind
    receive/verify, expenditure reimbursement, and follow-up
    expire/complete: validate actor/code, re-read inside the write
    transaction, check the declared transition, run the caller's
    check (segregation, evidence, expiry, …), then update and audit
    through :func:`apply_update`. The audit action defaults to
    ``<label>.<target>``.
    """
    actor, code = vt.require_actor_code(actor, code)
    with store.transaction():
        row = store.fetch(table, code, label)
        check_transition(str(row["status"]), target, transitions, noun)
        extra_values, extra_detail = check(row, actor) if check is not None else ({}, {})
        return apply_update(
            store,
            actor,
            code,
            {"status": target, **(values or {}), **extra_values},
            action or f"{label}.{target}",
            {**(detail or {}), **extra_detail},
            table=table,
            label=label,
        )


def set_status(
    store: Store,
    *,
    actor: str,
    table: str,
    label: str,
    code: str,
    status: str,
    statuses: tuple[str, ...],
    transitions: dict[str, tuple[str, ...]],
    audit_action: str,
    guard: StatusGuard | None = None,
) -> Row:
    """Move one code-keyed record through its declared lifecycle.

    The single implementation behind every entity's status command: validate,
    re-read inside the write transaction, check the declared transition, run
    the optional cross-entity guard, update, and audit — atomically.
    """
    actor = vt.require_actor(actor)
    code = vt.require_code(code)
    status = vt.require_choice(status, statuses, "status")
    with store.transaction():
        row = store.fetch(table, code, label)
        check_transition(str(row["status"]), status, transitions, label)
        if guard is not None:
            guard(store, row, status)
        update_row(store, table, code, {"status": status})
        store.audit_action(actor, audit_action, code, **{"from": row["status"]}, to=status)
        return store.fetch(table, code, label)
