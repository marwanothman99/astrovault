"""Observing runs: scheduled telescope time against an allocation.

A run books one telescope (and optionally the instrument mounted on it) for
one observer inside a UTC window, charged against one awarded allocation.
Conflict rules, all re-read inside the write transaction:

- No overlap with a non-cancelled run for the same telescope, instrument,
  or observer (adjacency, ``end == start``, is allowed). A weather-lost run
  still blocks its slot — the telescope was held — but frees allocation
  time, as does a cancelled run.
- The instrument, if given, must currently be mounted on that telescope.
- The run's telescope must be the allocation's telescope, and the
  allocation must be awarded.
- Allocation accounting: scheduled and in-progress runs consume their
  planned duration, completed runs consume their actual minutes, cancelled
  and weather-lost runs consume nothing. The total may never exceed the
  allocated minutes.
"""

from __future__ import annotations

from datetime import datetime

from astrovault.allocations import fetch_allocation, with_cost
from astrovault.declarations import RUN_STATUSES, RUN_TRANSITIONS
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.registry_common import check_transition, ensure_absent, now_text, page_bounds
from astrovault.store import Row, Store
from astrovault.validation import (
    escape_like,
    format_datetime,
    optional_text,
    parse_datetime,
    require_actor,
    require_choice,
    require_code,
    require_int,
)

MAX_RUN_MINUTES = 24 * 60
# A completed run may overrun its window by up to an hour of actual time.
ACTUAL_TOLERANCE_MINUTES = 60
# SQL duration of a stored run window, in whole minutes (windows are
# minute-aligned by validation, so the +0.5 only absorbs float error).
DURATION_SQL = "CAST((julianday(r.ends_at) - julianday(r.starts_at)) * 1440 + 0.5 AS INTEGER)"


def parse_window(starts_at: str, ends_at: str) -> tuple[datetime, datetime, int]:
    """Validate a run window: minute-aligned, positive, at most 24 hours."""
    starts = parse_datetime(starts_at, "starts_at")
    ends = parse_datetime(ends_at, "ends_at")
    for label, moment in (("starts_at", starts), ("ends_at", ends)):
        if moment.second or moment.microsecond:
            raise ValidationError(
                f"{label} must be aligned to a whole minute: {format_datetime(moment)}",
                code="datetime_not_minute_aligned",
            )
    minutes = int((ends - starts).total_seconds()) // 60
    if minutes <= 0:
        raise ValidationError(
            f"ends_at {format_datetime(ends)} must be after starts_at "
            f"{format_datetime(starts)}",
            code="invalid_time_window",
        )
    if minutes > MAX_RUN_MINUTES:
        raise ValidationError(
            f"a run may last at most {MAX_RUN_MINUTES} minutes: {minutes}",
            code="run_too_long",
        )
    return starts, ends, minutes


def enrich_run(row: Row) -> Row:
    starts = parse_datetime(str(row["starts_at"]), "starts_at")
    ends = parse_datetime(str(row["ends_at"]), "ends_at")
    row["duration_minutes"] = int((ends - starts).total_seconds()) // 60
    return with_cost(row)


def fetch_run(store: Store, code: str) -> Row:
    row = store.query_one(
        "SELECT r.*, t.hourly_rate_cents, "
        "(SELECT COUNT(*) FROM run_targets rt WHERE rt.run_code = r.code) "
        "AS target_count "
        "FROM observing_runs r JOIN telescopes t ON t.code = r.telescope_code "
        "WHERE r.code = ?",
        (code,),
    )
    if row is None:
        raise NotFoundError(f"run not found: {code}", code="run_not_found")
    return enrich_run(row)


def consumed_minutes(store: Store, allocation_id: int, *, exclude_code: str | None = None) -> int:
    """Minutes an allocation has committed, per the accounting rules above."""
    row = store.query_one(
        "SELECT COALESCE(SUM(CASE WHEN r.status = 'completed' "  # noqa: S608
        f"THEN COALESCE(r.actual_minutes, {DURATION_SQL}) ELSE {DURATION_SQL} END), 0) "
        "AS total FROM observing_runs r WHERE r.allocation_id = ? "
        "AND r.status IN ('scheduled', 'in_progress', 'completed') "
        "AND (? IS NULL OR r.code != ?)",
        (allocation_id, exclude_code, exclude_code),
    )
    return int(row["total"]) if row else 0


def _check_overlap(
    store: Store,
    *,
    column: str,
    value: str,
    label: str,
    starts_text: str,
    ends_text: str,
) -> None:
    # ``column`` comes only from the static tuple in create_run.
    clash = store.query_one(
        f"SELECT code FROM observing_runs WHERE {column} = ? "  # noqa: S608
        "AND status != 'cancelled' AND starts_at < ? AND ends_at > ? "
        "ORDER BY starts_at LIMIT 1",
        (value, ends_text, starts_text),
    )
    if clash is not None:
        raise ConflictError(
            f"{label} {value} already has run {clash['code']} overlapping this window",
            code=f"{label}_overlap",
        )


def create_run(
    store: Store,
    *,
    actor: str,
    code: str,
    allocation_id: int,
    telescope_code: str,
    observer_code: str,
    starts_at: str,
    ends_at: str,
    instrument_code: str | None = None,
    notes: str = "",
) -> Row:
    actor = require_actor(actor)
    code = require_code(code)
    allocation_id = require_int(allocation_id, "allocation_id", minimum=1, maximum=10**12)
    telescope_code = require_code(telescope_code, "telescope_code")
    observer_code = require_code(observer_code, "observer_code")
    instrument_code = require_code(instrument_code, "instrument_code") if instrument_code else None
    starts, ends, minutes = parse_window(starts_at, ends_at)
    starts_text, ends_text = format_datetime(starts), format_datetime(ends)
    notes = optional_text(notes, "notes")
    with store.transaction():
        ensure_absent(store, "observing_runs", code, "run")
        allocation = fetch_allocation(store, allocation_id)
        if allocation["status"] != "awarded":
            raise StateError(
                f"allocation {allocation_id} is {allocation['status']}; "
                "runs book against awarded allocations",
                code="allocation_not_awarded",
            )
        if allocation["telescope_code"] != telescope_code:
            raise ConflictError(
                f"allocation {allocation_id} is for telescope "
                f"{allocation['telescope_code']}, not {telescope_code}",
                code="allocation_telescope_mismatch",
            )
        telescope = store.fetch("telescopes", telescope_code, "telescope")
        if telescope["status"] == "decommissioned":
            raise ConflictError(
                f"telescope {telescope_code} is decommissioned",
                code="telescope_decommissioned",
            )
        observer = store.fetch("investigators", observer_code, "investigator")
        if observer["status"] != "active":
            raise ConflictError(
                f"observer {observer_code} is {observer['status']}",
                code="observer_not_active",
            )
        if instrument_code is not None:
            instrument = store.fetch("instruments", instrument_code, "instrument")
            if instrument["telescope_code"] != telescope_code:
                raise ConflictError(
                    f"instrument {instrument_code} is not mounted on {telescope_code} "
                    f"(mounted on: {instrument['telescope_code'] or 'nothing'})",
                    code="instrument_not_mounted",
                )
        checks = (
            [("instrument_code", instrument_code, "instrument")] if instrument_code else []
        ) + [
            ("telescope_code", telescope_code, "telescope"),
            ("observer_code", observer_code, "observer"),
        ]
        for column, value, label in checks:
            _check_overlap(
                store,
                column=column,
                value=value,
                label=label,
                starts_text=starts_text,
                ends_text=ends_text,
            )
        allocated = int(allocation["allocated_minutes"])
        consumed = consumed_minutes(store, allocation_id)
        if consumed + minutes > allocated:
            raise ConflictError(
                f"run of {minutes} minutes would bring allocation {allocation_id} to "
                f"{consumed + minutes} of {allocated} allocated minutes",
                code="allocation_time_exceeded",
            )
        stamp = now_text()
        store.conn.execute(
            "INSERT INTO observing_runs(code, allocation_id, telescope_code, "
            "instrument_code, observer_code, starts_at, ends_at, status, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'scheduled', ?, ?, ?)",
            (
                code,
                allocation_id,
                telescope_code,
                instrument_code,
                observer_code,
                starts_text,
                ends_text,
                notes,
                stamp,
                stamp,
            ),
        )
        store.audit(
            actor,
            "run.create",
            "run",
            code,
            {
                "allocation": allocation_id,
                "telescope": telescope_code,
                "observer": observer_code,
                "minutes": minutes,
            },
        )
        return fetch_run(store, code)


def get_run(store: Store, code: str) -> Row:
    return fetch_run(store, require_code(code))


def list_runs(
    store: Store,
    *,
    status: str | None = None,
    telescope_code: str | None = None,
    observer_code: str | None = None,
    allocation_id: int | None = None,
    search: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    if status is not None:
        status = require_choice(status, RUN_STATUSES, "status")
    if telescope_code is not None:
        telescope_code = require_code(telescope_code, "telescope_code")
    if observer_code is not None:
        observer_code = require_code(observer_code, "observer_code")
    if allocation_id is not None:
        allocation_id = require_int(allocation_id, "allocation_id", minimum=1, maximum=10**12)
    limit, offset = page_bounds(limit, offset)
    where = (
        "WHERE (:status IS NULL OR r.status = :status) "
        "AND (:telescope IS NULL OR r.telescope_code = :telescope) "
        "AND (:observer IS NULL OR r.observer_code = :observer) "
        "AND (:allocation IS NULL OR r.allocation_id = :allocation) "
        "AND (:pattern IS NULL OR r.code LIKE :pattern ESCAPE '\\' "
        "OR r.notes LIKE :pattern ESCAPE '\\')"
    )
    params: dict[str, object] = {
        "status": status,
        "telescope": telescope_code,
        "observer": observer_code,
        "allocation": allocation_id,
        "pattern": f"%{escape_like(search)}%" if search else None,
    }
    count = store.conn.execute(
        f"SELECT COUNT(*) AS n FROM observing_runs r {where}",  # noqa: S608
        params,
    ).fetchone()
    rows = [
        enrich_run(dict(row))
        for row in store.conn.execute(
            "SELECT r.*, t.hourly_rate_cents, "  # noqa: S608
            "(SELECT COUNT(*) FROM run_targets rt WHERE rt.run_code = r.code) "
            "AS target_count FROM observing_runs r "
            f"JOIN telescopes t ON t.code = r.telescope_code {where} "
            "ORDER BY r.starts_at, r.code LIMIT :limit OFFSET :offset",
            {**params, "limit": limit, "offset": offset},
        ).fetchall()
    ]
    return rows, int(count["n"])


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
