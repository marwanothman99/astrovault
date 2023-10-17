"""Observing run lifecycle: start, complete, cancel, weather-lost.

Transitions follow the declared table. Starting has no schedule-window
check (operators run late) but is safety-gated, re-read inside the write
transaction: no live blocking maintenance window covering the run, no
engaged interlock on its site/telescope/instrument, and conditions not
freshly unsafe unless the operator overrides with a reason that lands in
the audit trail with their name. Unknown conditions warn in the audit
and the response; they do not block. Completing records actual minutes
— at most the window plus a one-hour tolerance — and re-checks the
allocation cap with the actual figure replacing the planned duration.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.allocations import fetch_allocation
from astrovault.declarations import RUN_TRANSITIONS
from astrovault.errors import ConflictError
from astrovault.interlocks import ensure_no_engaged_interlock
from astrovault.maintenance import ensure_no_blocking_window
from astrovault.runs import consumed_minutes, fetch_run
from astrovault.safety_common import RunAssets
from astrovault.site_thresholds import ensure_conditions_allow_start
from astrovault.store import Row, Store

# A completed run may overrun its window by up to an hour of actual time.
ACTUAL_TOLERANCE_MINUTES = 60


def _transition(
    store: Store,
    *,
    actor: str,
    code: str,
    target: str,
    actual_minutes: int | None = None,
    override_conditions: str | None = None,
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    with store.transaction():
        run = fetch_run(store, code)
        rc.check_transition(str(run["status"]), target, RUN_TRANSITIONS, "run")
        detail: dict[str, object] = {"from": run["status"], "to": target}
        conditions: dict[str, object] | None = None
        if target == "in_progress":
            telescope = store.fetch("telescopes", str(run["telescope_code"]), "telescope")
            assets = RunAssets(
                str(telescope["site_code"]),
                str(run["telescope_code"]),
                run["instrument_code"],
            )
            ensure_no_blocking_window(
                store,
                assets,
                starts_text=str(run["starts_at"]),
                ends_text=str(run["ends_at"]),
            )
            ensure_no_engaged_interlock(store, assets)
            conditions = ensure_conditions_allow_start(
                store, assets.site_code, override_reason=override_conditions
            )
            detail["conditions_status"] = conditions["status"]
            detail["conditions_reason"] = conditions["reason"]
            if conditions["override_reason"] is not None:
                detail["conditions_override_reason"] = conditions["override_reason"]
                detail["conditions_override_actor"] = actor
        if target == "completed":
            duration = int(run["duration_minutes"])
            actual = duration if actual_minutes is None else actual_minutes
            actual = v.require_int(
                actual, "actual_minutes", minimum=0, maximum=duration + ACTUAL_TOLERANCE_MINUTES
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
                (target, actual, rc.now_text(), code),
            )
        else:
            store.conn.execute(
                "UPDATE observing_runs SET status = ?, updated_at = ? WHERE code = ?",
                (target, rc.now_text(), code),
            )
        store.audit(actor, f"run.{target}", "run", code, detail)
        updated = fetch_run(store, code)
        if conditions is not None:
            updated["conditions"] = conditions
        return updated


def start_run(
    store: Store, *, actor: str, code: str, override_conditions: str | None = None
) -> Row:
    """Start a scheduled run, safety-gated (see module docstring)."""
    return _transition(
        store,
        actor=actor,
        code=code,
        target="in_progress",
        override_conditions=override_conditions,
    )


def complete_run(store: Store, *, actor: str, code: str, actual_minutes: int | None = None) -> Row:
    return _transition(
        store, actor=actor, code=code, target="completed", actual_minutes=actual_minutes
    )


def cancel_run(store: Store, *, actor: str, code: str) -> Row:
    return _transition(store, actor=actor, code=code, target="cancelled")


def weather_lost_run(store: Store, *, actor: str, code: str) -> Row:
    return _transition(store, actor=actor, code=code, target="weather_lost")
