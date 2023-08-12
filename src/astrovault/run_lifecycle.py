"""Observing run lifecycle: start, complete, cancel, weather-lost.

Transitions follow the declared table; starting has no window check
(operators run late), while completing records actual minutes — at most
the window plus a one-hour tolerance — and re-checks the allocation cap
with the actual figure replacing the planned duration.
"""

from __future__ import annotations

from astrovault.allocations import fetch_allocation
from astrovault.declarations import RUN_TRANSITIONS
from astrovault.errors import ConflictError
from astrovault.registry_common import check_transition, now_text
from astrovault.runs import consumed_minutes, fetch_run
from astrovault.store import Row, Store
from astrovault.validation import require_actor, require_code, require_int

# A completed run may overrun its window by up to an hour of actual time.
ACTUAL_TOLERANCE_MINUTES = 60


def _transition(
    store: Store,
    *,
    actor: str,
    code: str,
    target: str,
    actual_minutes: int | None = None,
) -> Row:
    actor = require_actor(actor)
    code = require_code(code)
    with store.transaction():
        run = fetch_run(store, code)
        check_transition(str(run["status"]), target, RUN_TRANSITIONS, "run")
        detail: dict[str, object] = {"from": run["status"], "to": target}
        if target == "completed":
            duration = int(run["duration_minutes"])
            actual = duration if actual_minutes is None else actual_minutes
            actual = require_int(
                actual,
                "actual_minutes",
                minimum=0,
                maximum=duration + ACTUAL_TOLERANCE_MINUTES,
            )
            allocation = fetch_allocation(store, int(run["allocation_id"]))
            others = consumed_minutes(store, int(run["allocation_id"]), exclude_code=code)
            if others + actual > int(allocation["allocated_minutes"]):
                raise ConflictError(
                    f"actual {actual} minutes would bring allocation "
                    f"{run['allocation_id']} to {others + actual} of "
                    f"{allocation['allocated_minutes']} allocated minutes",
                    code="allocation_time_exceeded",
                )
            detail["actual_minutes"] = actual
            store.conn.execute(
                "UPDATE observing_runs SET status = ?, actual_minutes = ?, "
                "updated_at = ? WHERE code = ?",
                (target, actual, now_text(), code),
            )
        else:
            store.conn.execute(
                "UPDATE observing_runs SET status = ?, updated_at = ? WHERE code = ?",
                (target, now_text(), code),
            )
        store.audit(actor, f"run.{target}", "run", code, detail)
        return fetch_run(store, code)


def start_run(store: Store, *, actor: str, code: str) -> Row:
    """Start a scheduled run; operators may run late, so no window check."""
    return _transition(store, actor=actor, code=code, target="in_progress")


def complete_run(store: Store, *, actor: str, code: str, actual_minutes: int | None = None) -> Row:
    return _transition(
        store, actor=actor, code=code, target="completed", actual_minutes=actual_minutes
    )


def cancel_run(store: Store, *, actor: str, code: str) -> Row:
    return _transition(store, actor=actor, code=code, target="cancelled")


def weather_lost_run(store: Store, *, actor: str, code: str) -> Row:
    return _transition(store, actor=actor, code=code, target="weather_lost")
