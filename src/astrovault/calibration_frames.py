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

from datetime import timedelta

from astrovault import validation as v
from astrovault.declarations import (
    CALIBRATION_FRAME_STATUSES,
    CALIBRATION_FRAME_TRANSITIONS,
    CALIBRATION_KINDS,
)
from astrovault.errors import ConflictError, ValidationError
from astrovault.registry_common import check_transition, fetch_by_id, now_text, page_bounds
from astrovault.store import Row, Store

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
    actor = v.require_actor(actor)
    plan_code = v.require_code(plan_code, "plan_code")
    run_code = v.require_code(run_code, "run_code") if run_code else None
    captured = v.parse_datetime(captured_at, "captured_at")
    file_path = v.require_text(file_path, "file_path", max_length=1000)
    checksum = v.require_sha256(checksum_sha256)
    quality_notes = v.optional_text(quality_notes, "quality_notes")
    with store.transaction():
        plan = store.fetch("calibration_plans", plan_code, "calibration_plan")
        if plan["status"] != "active":
            raise ConflictError(
                f"calibration plan {plan_code} is {plan['status']}; "
                "frames record against active plans",
                code="calibration_plan_not_active",
            )
        captured_date = captured.date().isoformat()
        if plan["valid_from"] and captured_date < str(plan["valid_from"]):
            raise ConflictError(
                f"frame captured {captured_date} before plan validity "
                f"from {plan['valid_from']}",
                code="frame_outside_plan_validity",
            )
        if plan["valid_until"] and captured_date > str(plan["valid_until"]):
            raise ConflictError(
                f"frame captured {captured_date} after plan validity "
                f"until {plan['valid_until']}",
                code="frame_outside_plan_validity",
            )
        if run_code is not None:
            run = store.fetch("observing_runs", run_code, "run")
            if run["instrument_code"] != plan["instrument_code"]:
                raise ConflictError(
                    f"run {run_code} used instrument {run['instrument_code'] or 'none'}, "
                    f"plan {plan_code} is for {plan['instrument_code']}",
                    code="frame_instrument_mismatch",
                )
        duplicate = store.query_one(
            "SELECT id FROM calibration_frames WHERE plan_code = ? AND checksum_sha256 = ?",
            (plan_code, checksum),
        )
        if duplicate is not None:
            raise ConflictError(
                f"checksum already recorded under plan {plan_code} as frame {duplicate['id']}",
                code="calibration_frame_exists",
            )
        stamp = now_text()
        cursor = store.conn.execute(
            "INSERT INTO calibration_frames(plan_code, run_code, captured_at, file_path, "
            "checksum_sha256, status, quality_notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, 'captured', ?, ?, ?)",
            (
                plan_code,
                run_code,
                v.format_datetime(captured),
                file_path,
                checksum,
                quality_notes,
                stamp,
                stamp,
            ),
        )
        frame_id = int(cursor.lastrowid or 0)
        store.audit(
            actor,
            "calibration_frame.record",
            "calibration_frame",
            str(frame_id),
            {"plan": plan_code, "run": run_code},
        )
        return fetch_by_id(store, "calibration_frames", frame_id, "calibration_frame")


def get_calibration_frame(store: Store, frame_id: int) -> Row:
    frame_id = v.require_int(frame_id, "frame_id", minimum=1, maximum=10**12)
    return fetch_by_id(store, "calibration_frames", frame_id, "calibration_frame")


def list_calibration_frames(
    store: Store,
    *,
    plan_code: str | None = None,
    run_code: str | None = None,
    status: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    if plan_code is not None:
        plan_code = v.require_code(plan_code, "plan_code")
    if run_code is not None:
        run_code = v.require_code(run_code, "run_code")
    if status is not None:
        status = v.require_choice(status, CALIBRATION_FRAME_STATUSES, "status")
    limit, offset = page_bounds(limit, offset)
    where = (
        "WHERE (:plan IS NULL OR plan_code = :plan) "
        "AND (:run IS NULL OR run_code = :run) "
        "AND (:status IS NULL OR status = :status)"
    )
    params: dict[str, object] = {"plan": plan_code, "run": run_code, "status": status}
    count = store.conn.execute(
        f"SELECT COUNT(*) AS n FROM calibration_frames {where}",  # noqa: S608
        params,
    ).fetchone()
    rows = [
        dict(row)
        for row in store.conn.execute(
            f"SELECT * FROM calibration_frames {where} "  # noqa: S608
            "ORDER BY captured_at, id LIMIT :limit OFFSET :offset",
            {**params, "limit": limit, "offset": offset},
        ).fetchall()
    ]
    return rows, int(count["n"])


def _decide_frame(
    store: Store, *, actor: str, frame_id: int, status: str, reason: str, notes: str
) -> Row:
    actor = v.require_actor(actor)
    frame_id = v.require_int(frame_id, "frame_id", minimum=1, maximum=10**12)
    if status == "rejected":
        reason = v.require_text(reason, "rejection_reason")
    notes = v.optional_text(notes, "quality_notes")
    with store.transaction():
        frame = fetch_by_id(store, "calibration_frames", frame_id, "calibration_frame")
        check_transition(
            str(frame["status"]), status, CALIBRATION_FRAME_TRANSITIONS, "calibration_frame"
        )
        store.conn.execute(
            "UPDATE calibration_frames SET status = ?, rejection_reason = ?, "
            "quality_notes = CASE WHEN ? != '' THEN ? ELSE quality_notes END, "
            "updated_at = ? WHERE id = ?",
            (status, reason, notes, notes, now_text(), frame_id),
        )
        store.audit(
            actor,
            f"calibration_frame.{status}",
            "calibration_frame",
            str(frame_id),
            {"from": frame["status"], "reason": reason},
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
    start = v.parse_date(from_date, "from_date")
    end = v.parse_date(to_date, "to_date")
    if end < start:
        raise ValidationError(
            f"to_date {end.isoformat()} is before from_date {start.isoformat()}",
            code="invalid_date_range",
        )
    if (end - start).days > MAX_COVERAGE_DAYS:
        raise ValidationError(
            f"coverage range {start.isoformat()}..{end.isoformat()} "
            f"exceeds {MAX_COVERAGE_DAYS} days",
            code="date_range_too_wide",
        )
    if instrument_code is not None:
        instrument_code = v.require_code(instrument_code, "instrument_code")
    if kind is not None:
        kind = v.require_choice(kind, CALIBRATION_KINDS, "kind")
    rows = store.query(
        "SELECT p.code AS plan_code, p.instrument_code, p.kind, p.cadence, "
        "p.required_count, COUNT(f.id) AS accepted_count "
        "FROM calibration_plans p "
        "LEFT JOIN calibration_frames f ON f.plan_code = p.code "
        "AND f.status = 'accepted' AND f.captured_at >= ? AND f.captured_at < ? "
        "WHERE p.status = 'active' "
        "AND (p.valid_from IS NULL OR p.valid_from <= ?) "
        "AND (p.valid_until IS NULL OR p.valid_until >= ?) "
        "AND (? IS NULL OR p.instrument_code = ?) "
        "AND (? IS NULL OR p.kind = ?) "
        "GROUP BY p.code, p.instrument_code, p.kind, p.cadence, p.required_count "
        "ORDER BY p.instrument_code, p.kind, p.code",
        (
            f"{start.isoformat()}T00:00:00Z",
            f"{(end + timedelta(days=1)).isoformat()}T00:00:00Z",
            end.isoformat(),
            start.isoformat(),
            instrument_code,
            instrument_code,
            kind,
            kind,
        ),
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
