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
- With ``enforce_visibility``, the window itself must satisfy the
  proposal's twilight and Moon-illumination constraints at its start,
  midpoint, and end (targets are enforced when planned).
- An optional duty operator (staff) must be active and hold a night
  shift at the telescope's site covering the whole run window;
  naming one who is not on shift refuses the booking.
- No overlap with a live blocking maintenance window covering the site,
  telescope, or instrument. Engaged safety interlocks do not refuse
  creation (the run may be planned ahead) but are flagged on the result;
  starting is where interlocks and conditions bite (see run_lifecycle).
"""

from __future__ import annotations

from datetime import datetime

from astrovault import constraints as constraint_profiles
from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.allocations import fetch_allocation, require_allocation_telescope, with_cost
from astrovault.declarations import RUN_STATUSES
from astrovault.errors import ConflictError, NotFoundError, StateError
from astrovault.interlocks import engaged_interlocks_for_run
from astrovault.maintenance import ensure_no_blocking_window
from astrovault.safety_common import RunAssets
from astrovault.shifts import require_duty_operator
from astrovault.store import Row, Store
from astrovault.telescopes import require_live_telescope

MAX_RUN_MINUTES = 24 * 60
# SQL duration of a stored run window, in whole minutes (windows are
# minute-aligned by validation, so the +0.5 only absorbs float error).
DURATION_SQL = "CAST((julianday(r.ends_at) - julianday(r.starts_at)) * 1440 + 0.5 AS INTEGER)"


def parse_window(starts_at: str, ends_at: str) -> tuple[datetime, datetime, int]:
    """Validate a run window: minute-aligned, positive, at most 24 hours."""
    return v.parse_time_window(
        starts_at, ends_at, max_minutes=MAX_RUN_MINUTES, noun="run", too_long_code="run_too_long"
    )


def enrich_run(row: Row) -> Row:
    starts = v.parse_datetime(str(row["starts_at"]), "starts_at")
    ends = v.parse_datetime(str(row["ends_at"]), "ends_at")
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
    store: Store, *, column: str, value: str, label: str, starts_text: str, ends_text: str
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
    enforce_visibility: bool = False,
    duty_operator_code: str | None = None,
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    allocation_id = v.require_int(allocation_id, "allocation_id", minimum=1, maximum=10**12)
    telescope_code = v.require_code(telescope_code, "telescope_code")
    observer_code = v.require_code(observer_code, "observer_code")
    instrument_code = (
        v.require_code(instrument_code, "instrument_code") if instrument_code else None
    )
    starts, ends, minutes = parse_window(starts_at, ends_at)
    starts_text, ends_text = v.format_datetime(starts), v.format_datetime(ends)
    notes = v.optional_text(notes, "notes")
    duty_operator_code = v.optional_code(duty_operator_code, "duty_operator_code")
    with store.transaction():
        rc.ensure_absent(store, "observing_runs", code, "run")
        allocation = fetch_allocation(store, allocation_id)
        if allocation["status"] != "awarded":
            raise StateError(
                f"allocation {allocation_id} is {allocation['status']}; "
                "runs book against awarded allocations",
                code="allocation_not_awarded",
            )
        require_allocation_telescope(allocation, telescope_code)
        telescope = require_live_telescope(store, telescope_code)
        if duty_operator_code is not None:
            require_duty_operator(
                store,
                staff_code=duty_operator_code,
                site_code=str(telescope["site_code"]),
                starts=starts,
                ends=ends,
            )
        observer = store.fetch("investigators", observer_code, "investigator")
        if observer["status"] != "active":
            raise ConflictError(
                f"observer {observer_code} is {observer['status']}", code="observer_not_active"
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
        if enforce_visibility:
            constraint_profiles.enforce_allocation_window(
                store,
                allocation_id=allocation_id,
                telescope_code=telescope_code,
                starts=starts,
                ends=ends,
            )
        assets = RunAssets(str(telescope["site_code"]), telescope_code, instrument_code)
        ensure_no_blocking_window(store, assets, starts_text=starts_text, ends_text=ends_text)
        allocated = int(allocation["allocated_minutes"])
        consumed = consumed_minutes(store, allocation_id)
        if consumed + minutes > allocated:
            raise ConflictError(
                f"run of {minutes} minutes would bring allocation {allocation_id} to "
                f"{consumed + minutes} of {allocated} allocated minutes",
                code="allocation_time_exceeded",
            )
        rc.insert_row(
            store,
            "observing_runs",
            {
                "code": code,
                "allocation_id": allocation_id,
                "telescope_code": telescope_code,
                "instrument_code": instrument_code,
                "observer_code": observer_code,
                "starts_at": starts_text,
                "ends_at": ends_text,
                "status": "scheduled",
                "notes": notes,
                "duty_operator_code": duty_operator_code,
            },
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
                "duty_operator": duty_operator_code,
            },
        )
        created = fetch_run(store, code)
        engaged = engaged_interlocks_for_run(store, assets)
        created["engaged_interlocks"] = engaged
        created["engaged_interlock_codes"] = [row["code"] for row in engaged]
        return created


def get_run(store: Store, code: str) -> Row:
    return fetch_run(store, v.require_code(code))


def list_runs(
    store: Store,
    *,
    status: str | None = None,
    telescope_code: str | None = None,
    observer_code: str | None = None,
    allocation_id: int | None = None,
    duty_operator_code: str | None = None,
    search: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    rows, total = rc.paged_rows(
        store,
        select=(
            "r.*, t.hourly_rate_cents, "
            "(SELECT COUNT(*) FROM run_targets rt WHERE rt.run_code = r.code) AS target_count"
        ),
        from_sql="FROM observing_runs r JOIN telescopes t ON t.code = r.telescope_code",
        where=(
            "WHERE (:status IS NULL OR r.status = :status) "
            "AND (:telescope IS NULL OR r.telescope_code = :telescope) "
            "AND (:observer IS NULL OR r.observer_code = :observer) "
            "AND (:allocation IS NULL OR r.allocation_id = :allocation) "
            "AND (:duty IS NULL OR r.duty_operator_code = :duty) "
            "AND (:pattern IS NULL OR r.code LIKE :pattern ESCAPE '\\' "
            "OR r.notes LIKE :pattern ESCAPE '\\')"
        ),
        params={
            "status": v.optional_choice(status, RUN_STATUSES, "status"),
            "telescope": v.optional_code(telescope_code, "telescope_code"),
            "observer": v.optional_code(observer_code, "observer_code"),
            "allocation": v.optional_int(allocation_id, "allocation_id", minimum=1, maximum=10**12),
            "duty": v.optional_code(duty_operator_code, "duty_operator_code"),
            "pattern": f"%{v.escape_like(search)}%" if search else None,
        },
        order_by="r.starts_at, r.code",
        limit=limit,
        offset=offset,
    )
    return [enrich_run(row) for row in rows], total
