"""Calibration plans: what calibration each instrument owes, and how often.

A plan declares, for one instrument, a kind of calibration frame (bias,
dark, flat, arc, standard-star, twilight-flat), the cadence at which it is
taken, how many accepted frames satisfy it, and the exact exposure time
(integer milliseconds; decimal seconds enter as text and sub-millisecond
values are refused). An optional validity window bounds when the plan
applies. Coverage against accepted frames lives in
:mod:`astrovault.calibration_frames`.
"""

from __future__ import annotations

from astrovault import validation as v
from astrovault.declarations import (
    CALIBRATION_CADENCES,
    CALIBRATION_KINDS,
    CALIBRATION_PLAN_STATUSES,
    CALIBRATION_PLAN_TRANSITIONS,
)
from astrovault.errors import ConflictError, ValidationError
from astrovault.registry_common import Page, ensure_absent, list_entities, now_text, set_status
from astrovault.store import Row, Store

MAX_REQUIRED_COUNT = 10_000
MAX_EXPOSURE_MS = 24 * 60 * 60 * 1000


def enrich_plan(row: Row) -> Row:
    """Report the exact exposure in decimal seconds beside integer ms."""
    row["exposure_seconds"] = v.format_milli(int(row["exposure_ms"]))
    return row


def _validity(valid_from: str | None, valid_until: str | None) -> tuple[str | None, str | None]:
    start = v.parse_date(valid_from, "valid_from").isoformat() if valid_from else None
    end = v.parse_date(valid_until, "valid_until").isoformat() if valid_until else None
    if start is not None and end is not None and end < start:
        raise ValidationError(
            f"valid_until {end} is before valid_from {start}", code="invalid_date_range"
        )
    return start, end


def create_calibration_plan(
    store: Store,
    *,
    actor: str,
    code: str,
    instrument_code: str,
    kind: str,
    cadence: str,
    required_count: int,
    exposure_seconds: str | int,
    valid_from: str | None = None,
    valid_until: str | None = None,
    notes: str = "",
) -> Row:
    actor = v.require_actor(actor)
    code = v.require_code(code)
    instrument_code = v.require_code(instrument_code, "instrument_code")
    kind = v.require_choice(kind, CALIBRATION_KINDS, "kind")
    cadence = v.require_choice(cadence, CALIBRATION_CADENCES, "cadence")
    required_count = v.require_int(
        required_count, "required_count", minimum=1, maximum=MAX_REQUIRED_COUNT
    )
    exposure_ms = v.parse_seconds_to_milliseconds(exposure_seconds, "exposure_seconds")
    exposure_ms = v.require_int(exposure_ms, "exposure_ms", minimum=1, maximum=MAX_EXPOSURE_MS)
    start, end = _validity(valid_from, valid_until)
    notes = v.optional_text(notes, "notes")
    with store.transaction():
        ensure_absent(store, "calibration_plans", code, "calibration_plan")
        instrument = store.fetch("instruments", instrument_code, "instrument")
        if instrument["status"] == "retired":
            raise ConflictError(
                f"instrument {instrument_code} is retired; it takes no new calibration plans",
                code="instrument_retired",
            )
        stamp = now_text()
        store.conn.execute(
            "INSERT INTO calibration_plans(code, instrument_code, kind, cadence, "
            "required_count, exposure_ms, status, valid_from, valid_until, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?)",
            (
                code,
                instrument_code,
                kind,
                cadence,
                required_count,
                exposure_ms,
                start,
                end,
                notes,
                stamp,
                stamp,
            ),
        )
        store.audit(
            actor,
            "calibration_plan.create",
            "calibration_plan",
            code,
            {"instrument": instrument_code, "kind": kind, "required_count": required_count},
        )
        return enrich_plan(store.fetch("calibration_plans", code, "calibration_plan"))


def get_calibration_plan(store: Store, code: str) -> Row:
    return enrich_plan(store.fetch("calibration_plans", v.require_code(code), "calibration_plan"))


def list_calibration_plans(
    store: Store,
    *,
    instrument_code: str | None = None,
    kind: str | None = None,
    page: Page | None = None,
) -> tuple[list[Row], int]:
    if instrument_code is not None:
        instrument_code = v.require_code(instrument_code, "instrument_code")
    if kind is not None:
        kind = v.require_choice(kind, CALIBRATION_KINDS, "kind")
    rows, total = list_entities(
        store,
        "calibration_plans",
        statuses=CALIBRATION_PLAN_STATUSES,
        search_columns=("code",),
        page=page,
        filters=(("instrument_code", instrument_code), ("kind", kind)),
    )
    return [enrich_plan(row) for row in rows], total


def set_calibration_plan_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    row = set_status(
        store,
        actor=actor,
        table="calibration_plans",
        label="calibration_plan",
        code=code,
        status=status,
        statuses=CALIBRATION_PLAN_STATUSES,
        transitions=CALIBRATION_PLAN_TRANSITIONS,
        audit_action="calibration_plan.status",
    )
    return enrich_plan(row)
