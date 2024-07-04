"""Target plans for observing runs: what to observe, in which order.

Targets join or leave a plan only while the run is still ``scheduled``;
once observing starts the plan is the record of intent and only each
target's outcome (``planned``/``observed``/``skipped``) may change.
Sequences are unique per run, and the planned minutes may not exceed the
run window — a plan that cannot fit the night is refused at booking time,
not discovered at 3 a.m. With ``enforce_visibility`` the target must
also satisfy the proposal's constraint profile at the run's start,
midpoint, and end.
"""

from __future__ import annotations

from astrovault import constraints as constraint_profiles
from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import RUN_TARGET_PRIORITIES, RUN_TARGET_STATUSES, RUN_TARGET_TRANSITIONS
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.runs import fetch_run
from astrovault.store import Row, Store

MAX_PLANNED_MINUTES = 24 * 60

_SELECT = (
    "SELECT rt.*, t.name AS target_name, t.object_type, t.ra_deg, t.dec_deg "
    "FROM run_targets rt JOIN targets t ON t.code = rt.target_code "
)


def _fetch_plan_entry(store: Store, run_code: str, target_code: str) -> Row:
    row = store.query_one(
        _SELECT + "WHERE rt.run_code = ? AND rt.target_code = ?", (run_code, target_code)
    )
    if row is None:
        raise NotFoundError(
            f"target {target_code} is not planned on run {run_code}", code="run_target_not_found"
        )
    return row


def _require_scheduled(store: Store, run_code: str) -> Row:
    run = fetch_run(store, run_code)
    if run["status"] != "scheduled":
        raise StateError(
            f"run {run_code} is {run['status']}; its target plan changes only " "while scheduled",
            code="run_not_scheduled",
        )
    return run


def add_run_target(
    store: Store,
    *,
    actor: str,
    run_code: str,
    target_code: str,
    sequence: int,
    planned_minutes: int,
    priority: str = "normal",
    enforce_visibility: bool = False,
) -> Row:
    actor = v.require_actor(actor)
    run_code = v.require_code(run_code, "run_code")
    target_code = v.require_code(target_code, "target_code")
    sequence = v.require_int(sequence, "sequence", minimum=1, maximum=10_000)
    planned_minutes = v.require_int(
        planned_minutes, "planned_minutes", minimum=1, maximum=MAX_PLANNED_MINUTES
    )
    priority = v.require_choice(priority, RUN_TARGET_PRIORITIES, "priority")
    with store.transaction():
        run = _require_scheduled(store, run_code)
        target = store.fetch("targets", target_code, "target")
        if target["status"] != "active":
            raise ConflictError(
                f"target {target_code} is {target['status']}", code="target_retired"
            )
        clash = store.query_one(
            "SELECT target_code, sequence FROM run_targets WHERE run_code = ? "
            "AND (target_code = ? OR sequence = ?)",
            (run_code, target_code, sequence),
        )
        if clash is not None and clash["target_code"] == target_code:
            raise ConflictError(
                f"target {target_code} is already planned on run {run_code}",
                code="run_target_exists",
            )
        if clash is not None:
            raise ConflictError(
                f"sequence {sequence} on run {run_code} is taken by "
                f"{clash['target_code']}; reorder the plan instead",
                code="sequence_taken",
            )
        if enforce_visibility:
            constraint_profiles.enforce_target_on_run(store, run=run, target=target)
        planned = store.query_one(
            "SELECT COALESCE(SUM(planned_minutes), 0) AS total FROM run_targets "
            "WHERE run_code = ?",
            (run_code,),
        )
        already = int(planned["total"]) if planned else 0
        if already + planned_minutes > int(run["duration_minutes"]):
            raise ConflictError(
                f"planning {planned_minutes} more minutes would bring run "
                f"{run_code} to {already + planned_minutes} planned minutes, over "
                f"its {run['duration_minutes']}-minute window",
                code="planned_exceeds_run_duration",
            )
        rc.insert_row(
            store,
            "run_targets",
            {
                "run_code": run_code,
                "target_code": target_code,
                "sequence": sequence,
                "planned_minutes": planned_minutes,
                "priority": priority,
                "status": "planned",
            },
        )
        store.audit(
            actor,
            "run.add_target",
            "run",
            run_code,
            {"target": target_code, "sequence": sequence, "minutes": planned_minutes},
        )
        return _fetch_plan_entry(store, run_code, target_code)


def remove_run_target(store: Store, *, actor: str, run_code: str, target_code: str) -> Row:
    actor = v.require_actor(actor)
    run_code = v.require_code(run_code, "run_code")
    target_code = v.require_code(target_code, "target_code")
    with store.transaction():
        _require_scheduled(store, run_code)
        entry = _fetch_plan_entry(store, run_code, target_code)
        store.conn.execute(
            "DELETE FROM run_targets WHERE run_code = ? AND target_code = ?",
            (run_code, target_code),
        )
        store.audit(actor, "run.remove_target", "run", run_code, {"target": target_code})
        return entry


def list_run_targets(store: Store, run_code: str) -> tuple[list[Row], int]:
    run_code = v.require_code(run_code, "run_code")
    fetch_run(store, run_code)
    rows = store.query(_SELECT + "WHERE rt.run_code = ? ORDER BY rt.sequence", (run_code,))
    return rows, len(rows)


def reorder_run_targets(
    store: Store, *, actor: str, run_code: str, order: str
) -> tuple[list[Row], int]:
    """Reassign sequences 1..n from a comma-separated target order.

    The order must name exactly the targets already planned — a partial or
    padded list is refused rather than silently dropping or inventing plan
    entries.
    """
    actor = v.require_actor(actor)
    run_code = v.require_code(run_code, "run_code")
    wanted = [
        v.require_code(part.strip(), "target_code") for part in order.split(",") if part.strip()
    ]
    if not wanted or len(set(wanted)) != len(wanted):
        raise ValidationError(
            "order must list each planned target exactly once", code="invalid_reorder"
        )
    with store.transaction():
        _require_scheduled(store, run_code)
        current = [
            str(row["target_code"])
            for row in store.query(
                "SELECT target_code FROM run_targets WHERE run_code = ?", (run_code,)
            )
        ]
        if sorted(current) != sorted(wanted):
            raise ValidationError(
                f"order {wanted} does not match the targets planned on {run_code}: "
                f"{sorted(current)}",
                code="invalid_reorder",
            )
        # Park sequences far above the plan first so the unique constraint never sees
        # two entries claiming the same slot mid-reorder.
        store.conn.execute(
            "UPDATE run_targets SET sequence = sequence + 100000, updated_at = ? "
            "WHERE run_code = ?",
            (rc.now_text(), run_code),
        )
        for sequence, target_code in enumerate(wanted, start=1):
            store.conn.execute(
                "UPDATE run_targets SET sequence = ? WHERE run_code = ? " "AND target_code = ?",
                (sequence, run_code, target_code),
            )
        store.audit(actor, "run.reorder_targets", "run", run_code, {"order": wanted})
        return list_run_targets(store, run_code)


def mark_run_target(
    store: Store, *, actor: str, run_code: str, target_code: str, status: str
) -> Row:
    actor = v.require_actor(actor)
    run_code = v.require_code(run_code, "run_code")
    target_code = v.require_code(target_code, "target_code")
    status = v.require_choice(status, RUN_TARGET_STATUSES, "status")
    with store.transaction():
        run = fetch_run(store, run_code)
        if run["status"] != "in_progress":
            raise StateError(
                f"run {run_code} is {run['status']}; target outcomes are marked "
                "while it is in progress",
                code="run_not_in_progress",
            )
        entry = _fetch_plan_entry(store, run_code, target_code)
        rc.check_transition(str(entry["status"]), status, RUN_TARGET_TRANSITIONS, "run target")
        store.conn.execute(
            "UPDATE run_targets SET status = ?, updated_at = ? "
            "WHERE run_code = ? AND target_code = ?",
            (status, rc.now_text(), run_code, target_code),
        )
        store.audit(
            actor,
            "run.mark_target",
            "run",
            run_code,
            {"target": target_code, "from": entry["status"], "to": status},
        )
        return _fetch_plan_entry(store, run_code, target_code)
