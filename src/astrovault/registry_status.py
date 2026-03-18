"""Lifecycle transitions for code-keyed registry entities.

Split from ``registry_common`` at the lifecycle seam: one checked,
audited status move behind every entity's status command, with an
optional guard that re-reads related state inside the write
transaction and vetoes with a typed error (live child records, a
retired parent instrument, and the like).

Why transitions are data, not code
---------------------------------
Each entity declares its lifecycle as a mapping from a status to
the statuses it may move to, in its vocabulary module beside the
status words themselves. The generic mover here reads that map
and nothing else: it cannot invent a move the vocabulary did not
declare, and a reviewer checking whether, say, a retired
instrument can return to service reads one tuple, not a chain of
conditionals spread across commands. Same-status moves are
refused rather than treated as harmless no-ops, because an audit
entry claiming a transition that did not happen is worse than an
error: downstream readers trust the audit trail to say what
changed, and a no-op entry teaches them not to.

The guard contract
------------------
A guard runs inside the write transaction, after the row is
re-read and before the update lands, so the state it vetoes on
is the state the write would have committed against -- there is
no window where a child record appears between the check and the
status change. Guards raise typed state errors with their own
codes; the mover does not wrap or rename them, because the
operator needs the specific refusal ("this telescope still has
mounted instruments"), not a generic transition failure. A guard
must not write: it is a veto, and a veto that mutates would
survive in the transaction if a later check passed, which is
exactly the kind of invisible side effect this layer exists to
prevent.

What is audited
---------------
Every successful move writes one audit entry naming the actor,
the entity, the old status, and the new status, in the same
transaction as the update. Refused moves write nothing. That
asymmetry is deliberate: the audit trail is a record of what the
system did, and a refused attempt is visible in the caller's
exit code and error payload without polluting the history of
the entity itself.

Transitions and audit, together
-------------------------------
The status update and its audit entry commit in one
transaction, so the trail can never claim a transition the row
does not show, nor the row show a transition the trail lacks.
That atomicity is the foundation every later question --
"when was this instrument retired, and by whom" -- rests on,
and it is why status changes go through this mover rather than
through a generic update that happens to set the status column.

Same-status refusal, again in practice
--------------------------------------
An operator who re-runs a status command after a network hiccup
gets a refusal naming the current status, which tells them the
first run landed. Treating the repeat as success would leave
them unsure whether anything happened; the refusal is the
confirmation, phrased as an error because the requested change
is not available. Scripts that drive lifecycles branch on the
code and move on.

Guards compose by declaration
----------------------------
An entity needing two vetoes declares both in its guard, in
order, and the first refusal wins with its specific code. The
mover does not aggregate refusals into a list, because an
operator fixing one blocker at a time is the normal workflow
and a combined message would bury the actionable one.

The mover is small because the data is explicit
----------------------------------------------
With transitions as data and guards as declared vetoes, the
mover itself is a short, auditable sequence: read, check the
map, run the guard, update, audit. Every entity's lifecycle
behaviour is therefore reviewable in its vocabulary and guard,
and the shared sequence is tested once for all of them.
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
