"""Calibration frames and coverage: evidence a plan was actually satisfied.

A frame records one captured calibration file (reference plus SHA-256
checksum; the bytes live outside the database) against a plan, optionally
tied to the observing run that took it. Frames move
``captured -> accepted/rejected`` and an accepted frame may still be
rejected later when quality review catches up; rejection always needs a
reason. The same checksum twice under one plan is the same file recorded
twice and is refused.

Coverage answers, per active plan (grouped by instrument and kind), how
many accepted frames were captured inside a date range against the plan's
required count. It is one set-based query; a plan short of its requirement
is a deficit, and the CLI exits 1 while any deficit stands (a partial
answer, not an error: the report still prints in full).
"""

from __future__ import annotations

from astrovault import validation_text as vt
from astrovault import vocab_registry as vr
from astrovault.errors import conflict, refuse
from astrovault.registry_list import equals_clauses
from astrovault.registry_shapes import child_lister
from astrovault.registry_status import check_transition
from astrovault.registry_write import fetch_by_id, insert_row, now_text
from astrovault.store import Row, Store
from astrovault.validation_dates import format_datetime, parse_date, parse_datetime, parse_range
from astrovault.validation_numbers import require_actor_id, require_id

MAX_COVERAGE_DAYS = 3660


def record_calibration_frame(
    store: Store,
    *,
    actor: str,
    plan_code: str,
    captured_at: str,
    file_path: str,
    checksum_sha256: str,
    run_code: str | None = None,
    quality_notes: str = "",
) -> Row:
    actor, plan_code = vt.require_actor_code(actor, plan_code, "plan_code")
    run_code = vt.optional_code(run_code, "run_code")
    captured = parse_datetime(captured_at, "captured_at")
    file_path = vt.require_text(file_path, "file_path", max_length=1000)
    checksum = vt.require_sha256(checksum_sha256)
    quality_notes = vt.optional_text(quality_notes, "quality_notes")
    with store.transaction():
        plan = store.fetch("calibration_plans", plan_code, "calibration_plan")
        if plan["status"] != "active":
            raise conflict(
                "calibration_plan_not_active",
                f"calibration plan {plan_code} is {plan['status']}; "
                "frames record against active plans",
            )
        captured_date = captured.date().isoformat()
        if plan["valid_from"] and captured_date < str(plan["valid_from"]):
            raise conflict(
                "frame_outside_plan_validity",
                f"frame captured {captured_date} before plan validity "
                f"from {plan['valid_from']}",
            )
        if plan["valid_until"] and captured_date > str(plan["valid_until"]):
            raise conflict(
                "frame_outside_plan_validity",
                f"frame captured {captured_date} after plan validity "
                f"until {plan['valid_until']}",
            )
        if run_code is not None:
            run = store.fetch("observing_runs", run_code, "run")
            if run["instrument_code"] != plan["instrument_code"]:
                raise conflict(
                    "frame_instrument_mismatch",
                    f"run {run_code} used instrument {run['instrument_code'] or 'none'}, "
                    f"plan {plan_code} is for {plan['instrument_code']}",
                )
        duplicate = store.query_one(
            "SELECT id FROM calibration_frames WHERE plan_code = ? AND checksum_sha256 = ?",
            (plan_code, checksum),
        )
        if duplicate is not None:
            raise conflict(
                "calibration_frame_exists",
                f"checksum already recorded under plan {plan_code} as frame {duplicate['id']}",
            )
        frame_id = insert_row(
            store,
            "calibration_frames",
            {
                "plan_code": plan_code,
                "run_code": run_code,
                "captured_at": format_datetime(captured),
                "file_path": file_path,
                "checksum_sha256": checksum,
                "status": "captured",
                "quality_notes": quality_notes,
            },
        )
        store.audit_action(
            actor, "calibration_frame.record", str(frame_id), plan=plan_code, run=run_code
        )
        return fetch_by_id(store, "calibration_frames", frame_id, "calibration_frame")


def get_calibration_frame(store: Store, frame_id: int) -> Row:
    frame_id = require_id(frame_id, "frame_id")
    return fetch_by_id(store, "calibration_frames", frame_id, "calibration_frame")


list_calibration_frames = child_lister(
    "calibration_frames",
    "captured_at, id",
    (("plan_code", None), ("run_code", None), ("status", vr.CALIBRATION_FRAME_STATUSES)),
)


def _decide_frame(
    store: Store, *, actor: str, frame_id: int, status: str, reason: str, notes: str
) -> Row:
    actor, frame_id = require_actor_id(actor, frame_id, "frame_id")
    if status == "rejected":
        reason = vt.require_text(reason, "rejection_reason")
    notes = vt.optional_text(notes, "quality_notes")
    with store.transaction():
        frame = fetch_by_id(store, "calibration_frames", frame_id, "calibration_frame")
        check_transition(
            str(frame["status"]), status, vr.CALIBRATION_FRAME_TRANSITIONS, "calibration_frame"
        )
        store.conn.execute(
            "UPDATE calibration_frames SET status = ?, rejection_reason = ?, "
            "quality_notes = CASE WHEN ? != '' THEN ? ELSE quality_notes END, "
            "updated_at = ? WHERE id = ?",
            (status, reason, notes, notes, now_text(), frame_id),
        )
        store.audit_action(
            actor,
            f"calibration_frame.{status}",
            str(frame_id),
            **{"from": frame["status"]},
            reason=reason,
        )
        return fetch_by_id(store, "calibration_frames", frame_id, "calibration_frame")


def accept_calibration_frame(
    store: Store, *, actor: str, frame_id: int, quality_notes: str = ""
) -> Row:
    return _decide_frame(
        store, actor=actor, frame_id=frame_id, status="accepted", reason="", notes=quality_notes
    )


def reject_calibration_frame(
    store: Store, *, actor: str, frame_id: int, reason: str, quality_notes: str = ""
) -> Row:
    return _decide_frame(
        store, actor=actor, frame_id=frame_id, status="rejected", reason=reason, notes=quality_notes
    )


def calibration_coverage(
    store: Store,
    *,
    from_date: str,
    to_date: str,
    instrument_code: str | None = None,
    kind: str | None = None,
) -> dict[str, object]:
    """Accepted frames per active plan in a date range vs required count.

    Only plans whose validity window overlaps the range are reported. A
    plan with fewer accepted frames than required is a deficit; the caller
    (CLI) exits 1 while any deficit stands.
    """
    start = parse_date(from_date, "from_date")
    end = parse_date(to_date, "to_date")
    span = parse_range(start.isoformat(), end.isoformat())
    if (end - start).days > MAX_COVERAGE_DAYS:
        raise refuse(
            "date_range_too_wide",
            f"coverage range {start.isoformat()}..{end.isoformat()} "
            f"exceeds {MAX_COVERAGE_DAYS} days",
        )
    fragment, params = equals_clauses(
        {
            "p.instrument_code": vt.optional_code(instrument_code, "instrument_code"),
            "p.kind": vt.optional_choice(kind, vr.CALIBRATION_KINDS, "kind"),
        }
    )
    rows = store.query(
        "SELECT p.code AS plan_code, p.instrument_code, p.kind, p.cadence, "
        "p.required_count, COUNT(f.id) AS accepted_count "
        "FROM calibration_plans p "
        "LEFT JOIN calibration_frames f ON f.plan_code = p.code "
        "AND f.status = 'accepted' AND f.captured_at >= :from_ts "
        "AND f.captured_at < :to_ts "
        "WHERE p.status = 'active' "
        "AND (p.valid_from IS NULL OR p.valid_from <= :end_date) "
        "AND (p.valid_until IS NULL OR p.valid_until >= :start_date) AND "
        + fragment
        + " GROUP BY p.code, p.instrument_code, p.kind, p.cadence, p.required_count "
        "ORDER BY p.instrument_code, p.kind, p.code",
        {
            **params,
            "from_ts": span.from_ts,
            "to_ts": span.to_ts_exclusive,
            "end_date": end.isoformat(),
            "start_date": start.isoformat(),
        },
    )
    plans: list[dict[str, object]] = []
    for row in rows:
        required = int(row["required_count"])
        accepted = int(row["accepted_count"])
        deficit = max(required - accepted, 0)
        plans.append(
            {
                "plan_code": row["plan_code"],
                "instrument_code": row["instrument_code"],
                "kind": row["kind"],
                "cadence": row["cadence"],
                "required_count": required,
                "accepted_count": accepted,
                "deficit": deficit,
                "met": deficit == 0,
            }
        )
    deficits = [plan for plan in plans if not plan["met"]]
    return {
        "from_date": start.isoformat(),
        "to_date": end.isoformat(),
        "plans": plans,
        "deficits": deficits,
        "deficit_count": len(deficits),
        "met_count": len(plans) - len(deficits),
    }
