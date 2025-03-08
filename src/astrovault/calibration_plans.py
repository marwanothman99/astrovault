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

from astrovault.declarations_registry import (
    CALIBRATION_CADENCES,
    CALIBRATION_KINDS,
    CALIBRATION_PLAN_STATUSES,
    CALIBRATION_PLAN_TRANSITIONS,
)
from astrovault.errors import conflict, refuse
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.store import Row, Store
from astrovault.validation_dates import optional_date
from astrovault.validation_numbers import (
    format_milli,
    parse_seconds_to_milliseconds,
    require_int,
    resolve_exact_unit,
)
from astrovault.validation_text import (
    optional_text,
    require_actor_code,
    require_choice,
    require_code,
)

MAX_REQUIRED_COUNT = 10_000
MAX_EXPOSURE_MS = 24 * 60 * 60 * 1000


def enrich_plan(row: Row) -> Row:
    """Report the exact exposure in decimal seconds beside integer ms."""
    row["exposure_seconds"] = format_milli(int(row["exposure_ms"]))
    return row


def _validity(valid_from: str | None, valid_until: str | None) -> tuple[str | None, str | None]:
    start = optional_date(valid_from, "valid_from")
    end = optional_date(valid_until, "valid_until")
    if start is not None and end is not None and end < start:
        raise refuse("invalid_date_range", f"valid_until {end} is before valid_from {start}")
    return start, end


_insert = inserter("calibration_plans", "calibration_plan", enrich=enrich_plan)


def create_calibration_plan(
    store: Store,
    *,
    actor: str,
    code: str,
    instrument_code: str,
    kind: str,
    cadence: str,
    required_count: int,
    exposure_seconds: str | int | None = None,
    exposure_ms: int | None = None,
    valid_from: str | None = None,
    valid_until: str | None = None,
    notes: str = "",
) -> Row:
    actor, code = require_actor_code(actor, code)
    instrument_code = require_code(instrument_code, "instrument_code")
    kind = require_choice(kind, CALIBRATION_KINDS, "kind")
    cadence = require_choice(cadence, CALIBRATION_CADENCES, "cadence")
    required_count = require_int(
        required_count, "required_count", minimum=1, maximum=MAX_REQUIRED_COUNT
    )
    exposure_ms = require_int(
        resolve_exact_unit(
            exposure_seconds, exposure_ms, parse_seconds_to_milliseconds, "exposure_seconds"
        ),
        "exposure_ms",
        minimum=1,
        maximum=MAX_EXPOSURE_MS,
    )
    start, end = _validity(valid_from, valid_until)
    notes = optional_text(notes, "notes")
    with store.transaction():
        instrument = store.fetch("instruments", instrument_code, "instrument")
        if instrument["status"] == "retired":
            raise conflict(
                "instrument_retired",
                f"instrument {instrument_code} is retired; it takes no new calibration plans",
            )
        return _insert(
            store,
            {
                "code": code,
                "instrument_code": instrument_code,
                "kind": kind,
                "cadence": cadence,
                "required_count": required_count,
                "exposure_ms": exposure_ms,
                "status": "active",
                "valid_from": start,
                "valid_until": end,
                "notes": notes,
            },
            actor,
            instrument=instrument_code,
            kind=kind,
            required_count=required_count,
        )


get_calibration_plan, list_calibration_plans, set_calibration_plan_status = entity_shapes(
    "calibration_plans",
    "calibration_plan",
    CALIBRATION_PLAN_STATUSES,
    CALIBRATION_PLAN_TRANSITIONS,
    ("code",),
    filters=(("instrument_code", None), ("kind", CALIBRATION_KINDS)),
    enrich=enrich_plan,
)
