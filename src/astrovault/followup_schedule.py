"""Scheduling approved follow-ups and target-of-opportunity override.

Scheduling creates the observing run through the ordinary run rules
(``runs.create_run``: allocation cap, telescope/instrument/observer
overlap, mounted instrument, blocking maintenance) inside the same
transaction that marks the request scheduled and moves the event to
``following`` — any refusal rolls all of it back, so a request is
never scheduled without its run nor a run created for a request that
stayed approved. An allocation is required (named on the request or
supplied here): there is no uncharged ToO pool. The run window is
``starts_at`` plus ``requested_minutes`` and must start before the
request expires.

Interrupt is the ToO override: an approved follow-up cuts a scheduled
or in-progress run on the same telescope short. The victim becomes
``interrupted`` with its actual minutes recorded (consumed against its
allocation; the remainder is freed and the window no longer blocks
overlap), the reason and follow-up are stamped on the run, the PI is
notified in the same transaction, and the follow-up stays approved so
it can then schedule into the freed slot. One interrupt per follow-up.
The CLI declares this command under the ``safety`` permission group,
so in strict-actor mode only safety-officer and admin actors may do
it; a reason is always required.
"""

from __future__ import annotations

from datetime import timedelta

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import RUN_TRANSITIONS
from astrovault.errors import conflict, state
from astrovault.followups import enrich_followup, parse_as_of
from astrovault.notification_events import notification_detail, notify_run_interrupted
from astrovault.runs import create_run, fetch_run
from astrovault.store import Row, Store


def schedule_followup(
    store: Store,
    *,
    actor: str,
    code: str,
    run_code: str,
    starts_at: str,
    observer_code: str,
    allocation_id: int | None = None,
    instrument_code: str | None = None,
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    run_code = v.require_code(run_code, "run_code")
    observer_code = v.require_code(observer_code, "observer_code")
    instrument_code = v.optional_code(instrument_code, "instrument_code")
    allocation_id = v.optional_int(allocation_id, "allocation_id", minimum=1, maximum=10**12)
    starts = v.require_minute_aligned(v.parse_datetime(starts_at, "starts_at"), "starts_at")
    with store.transaction():
        request = store.fetch("followup_requests", code, "followup_request")
        if request["status"] != "approved":
            raise state(
                "followup_not_approved",
                f"follow-up {code} is {request['status']}; only approved follow-ups schedule",
            )
        if starts >= v.parse_datetime(str(request["expires_at"]), "expires_at"):
            raise state(
                "followup_expired",
                f"follow-up {code} expires at {request['expires_at']}; "
                f"it cannot start at {v.format_datetime(starts)}",
            )
        allocation = allocation_id if allocation_id is not None else request["allocation_id"]
        if allocation is None:
            raise conflict(
                "followup_allocation_required",
                f"follow-up {code} names no allocation; scheduling requires one "
                "(there is no uncharged ToO pool) — pass --allocation",
            )
        ends = starts + timedelta(minutes=int(request["requested_minutes"]))
        run = create_run(
            store,
            actor=actor,
            code=run_code,
            allocation_id=int(allocation),
            telescope_code=str(request["telescope_code"]),
            instrument_code=instrument_code or request["instrument_code"],
            observer_code=observer_code,
            starts_at=v.format_datetime(starts),
            ends_at=v.format_datetime(ends),
            notes=f"Transient follow-up {code} for event {request['event_code']}",
        )
        rc.update_row(
            store,
            "followup_requests",
            code,
            {"status": "scheduled", "run_code": run_code, "allocation_id": int(allocation)},
        )
        event = store.fetch("transient_events", str(request["event_code"]), "transient_event")
        if event["status"] in ("new", "triaged"):
            rc.update_row(store, "transient_events", str(event["code"]), {"status": "following"})
        store.audit(
            actor,
            "followup_request.scheduled",
            "followup_request",
            code,
            run=run_code,
            allocation=int(allocation),
            starts_at=run["starts_at"],
            ends_at=run["ends_at"],
            event=request["event_code"],
        )
        result = enrich_followup(store.fetch("followup_requests", code, "followup_request"), starts)
        result["run"] = run
        return result


def interrupt_run(
    store: Store,
    *,
    actor: str,
    code: str,
    run_code: str,
    actual_minutes: int,
    reason: str,
    at: str | None = None,
) -> Row:
    """Interrupt ``run_code`` for approved follow-up ``code`` (module doc)."""
    actor, code = v.require_actor_code(actor, code)
    run_code = v.require_code(run_code, "run_code")
    reason = v.require_text(reason, "reason")
    moment = parse_as_of(at)
    with store.transaction():
        request = store.fetch("followup_requests", code, "followup_request")
        if request["status"] != "approved":
            raise state(
                "followup_not_approved",
                f"follow-up {code} is {request['status']}; "
                "only an approved follow-up can interrupt a run",
            )
        if request["interrupted_run_code"]:
            raise conflict(
                "followup_already_interrupted",
                f"follow-up {code} already interrupted run "
                f"{request['interrupted_run_code']}; one override per follow-up",
            )
        if moment >= v.parse_datetime(str(request["expires_at"]), "expires_at"):
            raise state(
                "followup_expired",
                f"follow-up {code} expired at {request['expires_at']}",
            )
        run = fetch_run(store, run_code)
        rc.check_transition(str(run["status"]), "interrupted", RUN_TRANSITIONS, "run")
        if run["telescope_code"] != request["telescope_code"]:
            raise conflict(
                "interrupt_telescope_mismatch",
                f"run {run_code} is on telescope {run['telescope_code']}, "
                f"not the follow-up telescope {request['telescope_code']}",
            )
        actual = v.require_int(
            actual_minutes,
            "actual_minutes",
            minimum=0,
            maximum=int(run["duration_minutes"]) + 60,
        )
        interrupted_at = v.format_datetime(moment)
        rc.update_row(
            store,
            "observing_runs",
            run_code,
            {
                "status": "interrupted",
                "actual_minutes": actual,
                "interrupted_at": interrupted_at,
                "interruption_reason": reason,
                "interrupted_by_followup_code": code,
            },
        )
        rc.update_row(store, "followup_requests", code, {"interrupted_run_code": run_code})
        notification = notify_run_interrupted(
            store,
            run,
            followup_code=code,
            event_code=str(request["event_code"]),
            interrupted_at=interrupted_at,
            reason=reason,
            actual_minutes=actual,
        )
        store.audit(
            actor,
            "run.interrupted",
            "run",
            run_code,
            followup=code,
            event=request["event_code"],
            reason=reason,
            actual_minutes=actual,
            interrupted_at=interrupted_at,
            **notification_detail(notification),
        )
        result = enrich_followup(store.fetch("followup_requests", code, "followup_request"), moment)
        result["interrupted_run"] = fetch_run(store, run_code)
        result["notification_id"] = notification["id"]
        return result


def response_report(
    store: Store, *, as_of: str | None = None, limit: int = 100, offset: int = 0
) -> dict[str, object]:
    """Discovery-to-first-completed-follow-up minutes per event.

    Set-based: one grouped query over events left-joined to completed
    follow-ups (first completion per event), plus expired-pending
    counts derived at ``as_of``. Events with no completed follow-up
    report ``response_minutes`` as None and sort last.
    """
    moment = parse_as_of(as_of)
    limit, offset = rc.page_bounds(limit, offset)
    params = {"as_of": v.format_datetime(moment), "limit": limit, "offset": offset}
    rows = store.query(
        "SELECT e.code AS event_code, e.source, e.status, e.discovered_at, "
        "COUNT(f.code) AS followups, "
        "COALESCE(SUM(f.status = 'completed'), 0) AS completed_followups, "
        "MIN(CASE WHEN f.status = 'completed' THEN f.completed_at END) "
        "AS first_completed_at, "
        "COALESCE(SUM(f.status IN ('requested', 'approved') "
        "AND f.expires_at <= :as_of), 0) AS expired_pending "
        "FROM transient_events e "
        "LEFT JOIN followup_requests f ON f.event_code = e.code "
        "GROUP BY e.code, e.source, e.status, e.discovered_at "
        "ORDER BY first_completed_at IS NULL, e.discovered_at, e.code "
        "LIMIT :limit OFFSET :offset",
        params,
    )
    events: list[dict[str, object]] = []
    for row in rows:
        response_minutes: int | None = None
        if row["first_completed_at"]:
            discovered = v.parse_datetime(str(row["discovered_at"]), "discovered_at")
            completed = v.parse_datetime(str(row["first_completed_at"]), "completed_at")
            response_minutes = int((completed - discovered).total_seconds()) // 60
        events.append({**row, "response_minutes": response_minutes})
    totals = store.query_one(
        "SELECT (SELECT COUNT(*) FROM transient_events) AS events, "
        "(SELECT COUNT(*) FROM followup_requests WHERE status = 'completed') "
        "AS completed_followups, "
        "(SELECT COUNT(*) FROM followup_requests "
        "WHERE status IN ('requested', 'approved') AND expires_at <= :as_of) "
        "AS expired_pending, "
        "(SELECT COUNT(*) FROM followup_requests WHERE status = 'requested' "
        "AND expires_at > :as_of) AS pending_followups",
        {"as_of": v.format_datetime(moment)},
    )
    assert totals is not None  # noqa: S101 - aggregate always returns one row
    responded = [m for e in events if isinstance((m := e["response_minutes"]), int)]
    return {
        "as_of": v.format_datetime(moment),
        "events": events,
        "event_count": len(events),
        "responded_count": len(responded),
        "mean_response_minutes": (
            v.round_half_even_div(sum(responded), len(responded)) if responded else None
        ),
        "expired_pending": int(totals["expired_pending"]),
        "pending_followups": int(totals["pending_followups"]),
        "completed_followups": int(totals["completed_followups"]),
        "total_events": int(totals["events"]),
    }
