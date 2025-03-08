"""Survey visits: lifecycle and cadence compliance.

A visit is one cadence slot. Completing it records ``actual_at``
(defaulting to the scheduled instant) and may link the observing run
that executed it; the run must be on the program's telescope and not
cancelled/interrupted. Missed and weather-lost visits may be returned
to ``scheduled`` (the slot is retried, actual time cleared); completed
visits are terminal history.

Compliance answers, for an inclusive date window (default the program
window): how many visits the cadence expected (anchor-grid slots with
index below ``visits_planned`` falling in the window), how many
completed, the completion rate in basis points (round-half-even,
capped at 10000), counts by outcome, and the gaps between consecutive
completed visits whose interval exceeds 1.5 cadences — compared in
exact integers as ``2 * interval_minutes > 3 * cadence_minutes``, so a
gap of exactly 1.5 cadences is compliant, never a float judgement.
"""

from __future__ import annotations

from datetime import timedelta
from itertools import pairwise

from astrovault import registry_common as rc
from astrovault.declarations_engineering import (
    SURVEY_VISIT_STATUSES,
    SURVEY_VISIT_TRANSITIONS,
)
from astrovault.errors import conflict
from astrovault.registry_shapes import child_lister
from astrovault.store import Row, Store
from astrovault.validation_dates import (
    DateRange,
    format_datetime,
    parse_datetime,
    parse_range,
    require_minute_aligned,
)
from astrovault.validation_numbers import (
    require_id,
    round_half_even_div,
)
from astrovault.validation_text import (
    optional_code,
    require_actor,
    require_choice,
    require_code,
)


def _fetch_visit(store: Store, visit_id: int) -> Row:
    visit_id = require_id(visit_id, "visit_id")
    return rc.fetch_by_id(store, "survey_visits", visit_id, "survey_visit")


def get_visit(store: Store, visit_id: int) -> Row:
    return _fetch_visit(store, visit_id)


list_visits = child_lister(
    "survey_visits",
    "scheduled_at, id",
    (("program_code", None), ("status", SURVEY_VISIT_STATUSES), ("run_code", None)),
    parent=("program_code", "survey_programs", "survey_program"),
)


def set_visit_status(
    store: Store,
    *,
    actor: str,
    visit_id: int,
    status: str,
    actual_at: str | None = None,
    run_code: str | None = None,
) -> Row:
    actor = require_actor(actor)
    status = require_choice(status, SURVEY_VISIT_STATUSES, "status")
    run_code = optional_code(run_code, "run_code")
    actual_text = None
    if actual_at is not None:
        actual = require_minute_aligned(parse_datetime(actual_at, "actual_at"), "actual_at")
        actual_text = format_datetime(actual)
    with store.transaction():
        visit = _fetch_visit(store, visit_id)
        rc.check_transition(str(visit["status"]), status, SURVEY_VISIT_TRANSITIONS, "survey_visit")
        program = store.fetch("survey_programs", str(visit["program_code"]), "survey_program")
        values: dict[str, object] = {"status": status}
        if run_code is not None:
            run = store.fetch("observing_runs", run_code, "run")
            if run["telescope_code"] != program["telescope_code"]:
                raise conflict(
                    "visit_run_telescope_mismatch",
                    f"run {run_code} is on telescope {run['telescope_code']}, "
                    f"not the program telescope {program['telescope_code']}",
                )
            if run["status"] in ("cancelled", "interrupted"):
                raise conflict(
                    "visit_run_not_executed",
                    f"run {run_code} is {run['status']}; it cannot execute a visit",
                )
            values["run_code"] = run_code
        if status == "completed":
            values["actual_at"] = actual_text or visit["scheduled_at"]
        elif status == "scheduled":
            values["actual_at"] = None
        elif actual_text is not None:
            values["actual_at"] = actual_text
        rc.update_row(store, "survey_visits", int(visit["id"]), values)
        store.audit_action(
            actor,
            "survey_visit.status",
            str(visit["id"]),
            program=visit["program_code"],
            **{"from": visit["status"]},
            to=status,
            actual_at=values.get("actual_at"),
            run=values.get("run_code", visit["run_code"]),
        )
        return _fetch_visit(store, int(visit["id"]))


def _expected_slots(program: Row, window: DateRange) -> int:
    """Anchor-grid slots (index < visits_planned) inside the window."""
    anchor_text = program["schedule_anchor_at"] or f"{program['starts_on']}T00:00:00Z"
    anchor = parse_datetime(str(anchor_text), "schedule_anchor_at")
    cadence = timedelta(hours=int(program["cadence_hours"]))
    first = parse_datetime(window.from_ts, "from_date") if window.from_ts else anchor
    last_exclusive = (
        parse_datetime(window.to_ts_exclusive, "to_date")
        if window.to_ts_exclusive
        else anchor + cadence * int(program["visits_planned"])
    )
    # First grid index at or after the window start, exact timedelta math.
    index = 0 if first <= anchor else -(-(first - anchor) // cadence)
    count = 0
    while index < int(program["visits_planned"]) and anchor + cadence * index < last_exclusive:
        count += 1
        index += 1
    return count


def compliance_report(
    store: Store,
    code: str,
    *,
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict[str, object]:
    """Cadence compliance for one program; see module docstring."""
    code = require_code(code)
    program = store.fetch("survey_programs", code, "survey_program")
    window = parse_range(from_date or str(program["starts_on"]), to_date or str(program["ends_on"]))
    expected = _expected_slots(program, window)
    params = {"program": code, **window.params()}
    counts = store.query_one(
        "SELECT COUNT(*) AS total, "
        "COALESCE(SUM(status = 'completed'), 0) AS completed, "
        "COALESCE(SUM(status = 'missed'), 0) AS missed, "
        "COALESCE(SUM(status = 'weather-lost'), 0) AS weather_lost, "
        "COALESCE(SUM(status = 'cancelled'), 0) AS cancelled, "
        "COALESCE(SUM(status = 'scheduled'), 0) AS scheduled "
        "FROM survey_visits WHERE program_code = :program "
        "AND (:from_ts IS NULL OR scheduled_at >= :from_ts) "
        "AND (:to_ts IS NULL OR scheduled_at < :to_ts)",
        params,
    )
    assert counts is not None  # noqa: S101 - aggregate always returns one row
    completed_rows = store.query(
        "SELECT id, scheduled_at, COALESCE(actual_at, scheduled_at) AS done_at, run_code "
        "FROM survey_visits WHERE program_code = :program AND status = 'completed' "
        "AND (:from_ts IS NULL OR scheduled_at >= :from_ts) "
        "AND (:to_ts IS NULL OR scheduled_at < :to_ts) "
        "ORDER BY done_at, id",
        params,
    )
    cadence_minutes = int(program["cadence_hours"]) * 60
    gaps: list[dict[str, object]] = []
    for previous, current in pairwise(completed_rows):
        start = parse_datetime(str(previous["done_at"]), "actual_at")
        end = parse_datetime(str(current["done_at"]), "actual_at")
        interval = int((end - start).total_seconds()) // 60
        if 2 * interval > 3 * cadence_minutes:
            gaps.append(
                {
                    "from_visit_id": previous["id"],
                    "to_visit_id": current["id"],
                    "from_at": previous["done_at"],
                    "to_at": current["done_at"],
                    "interval_minutes": interval,
                    "cadence_minutes": cadence_minutes,
                }
            )
    completed = int(counts["completed"])
    completion_bps = (
        min(10_000, round_half_even_div(completed * 10_000, expected)) if expected else 0
    )
    return {
        "program_code": code,
        "field_code": program["field_code"],
        "status": program["status"],
        "cadence_hours": int(program["cadence_hours"]),
        "cadence_minutes": cadence_minutes,
        "visits_planned": int(program["visits_planned"]),
        "window": window.filters(),
        "expected_visits": expected,
        "completed_visits": completed,
        "missed_visits": int(counts["missed"]),
        "weather_lost_visits": int(counts["weather_lost"]),
        "cancelled_visits": int(counts["cancelled"]),
        "scheduled_visits": int(counts["scheduled"]),
        "total_visits": int(counts["total"]),
        "deficit_visits": max(expected - completed, 0),
        "completion_bps": completion_bps,
        "gaps": gaps,
        "gap_count": len(gaps),
        "compliant": completed >= expected and not gaps,
    }
