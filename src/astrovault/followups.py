"""Transient follow-up requests: segregated ToO approval and expiry.

A request asks for ``requested_minutes`` on one telescope for one
transient event, expiring at ``expires_at`` (the target-of-opportunity
deadline). A proposal and/or allocation may be named at request time;
when both are given they must agree, and an allocation must be for the
request telescope. Scheduling (``followup_schedule``) requires an
allocation — named here or supplied then — because every observing run
books against an awarded allocation; there is no uncharged ToO pool,
so ToO time is always accounted to some proposal. That decision is
deliberate and documented in the README.

Approval and decline are segregated: the deciding actor must differ
from ``requested_by``. A decision at or after ``expires_at`` is refused
as expired. ``expired`` is stored only by the explicit expire command
(requested/approved past expiry); reads derive ``is_expired`` for
requested/approved requests past expiry at the given ``as_of``, so an
un-actioned stale request is flagged in lists and reports without a
background sweeper.
"""

from __future__ import annotations

from datetime import datetime

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.allocations import fetch_allocation, require_allocation_telescope
from astrovault.declarations import FOLLOWUP_EXPIRABLE_STATUSES, FOLLOWUP_STATUSES
from astrovault.errors import conflict, denied, state
from astrovault.registry_shapes import insert_audited, lister
from astrovault.store import Row, Store
from astrovault.survey_programs import require_mounted_instrument
from astrovault.telescopes import require_live_telescope

MAX_REQUESTED_MINUTES = 1440


def parse_as_of(as_of: str | None) -> datetime:
    if as_of is None:
        return v.utc_now().replace(second=0, microsecond=0)
    return v.parse_datetime(as_of, "as_of")


def enrich_followup(row: Row, as_of: datetime) -> Row:
    expires = v.parse_datetime(str(row["expires_at"]), "expires_at")
    row["is_expired"] = row["status"] in FOLLOWUP_EXPIRABLE_STATUSES and expires <= as_of
    row["expired_as_of"] = v.format_datetime(as_of)
    return row


def create_followup(
    store: Store,
    *,
    actor: str,
    code: str,
    event_code: str,
    telescope_code: str,
    requested_minutes: int,
    expires_at: str,
    proposal_code: str | None = None,
    allocation_id: int | None = None,
    instrument_code: str | None = None,
    notes: str = "",
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    event_code = v.require_code(event_code, "event_code")
    telescope_code = v.require_code(telescope_code, "telescope_code")
    proposal_code = v.optional_code(proposal_code, "proposal_code")
    instrument_code = v.optional_code(instrument_code, "instrument_code")
    allocation_id = v.optional_int(allocation_id, "allocation_id", minimum=1, maximum=10**12)
    expires = v.require_minute_aligned(v.parse_datetime(expires_at, "expires_at"), "expires_at")
    values = rc.coded_values(
        code,
        "requested",
        event_code=event_code,
        proposal_code=proposal_code,
        allocation_id=allocation_id,
        telescope_code=telescope_code,
        instrument_code=instrument_code,
        requested_minutes=v.require_int(
            requested_minutes, "requested_minutes", minimum=1, maximum=MAX_REQUESTED_MINUTES
        ),
        requested_by=actor,
        expires_at=v.format_datetime(expires),
        notes=v.optional_text(notes, "notes"),
    )
    with store.transaction():
        rc.ensure_absent(store, "followup_requests", code, "followup_request")
        event = store.fetch("transient_events", event_code, "transient_event")
        if event["status"] in ("closed", "rejected"):
            raise state(
                "transient_event_closed",
                f"transient event {event_code} is {event['status']}; "
                "it takes no follow-up requests",
            )
        discovered = v.parse_datetime(str(event["discovered_at"]), "discovered_at")
        if expires <= discovered:
            raise conflict(
                "followup_expiry_before_discovery",
                f"expires_at {values['expires_at']} is not after discovery "
                f"{event['discovered_at']}",
            )
        require_live_telescope(store, telescope_code)
        if instrument_code is not None:
            require_mounted_instrument(store, telescope_code, instrument_code)
        if proposal_code is not None:
            store.fetch("proposals", proposal_code, "proposal")
        if allocation_id is not None:
            allocation = fetch_allocation(store, allocation_id)
            require_allocation_telescope(allocation, telescope_code)
            if proposal_code is not None and allocation["proposal_code"] != proposal_code:
                raise conflict(
                    "allocation_proposal_mismatch",
                    f"allocation {allocation_id} belongs to proposal "
                    f"{allocation['proposal_code']}, not {proposal_code}",
                )
            values["proposal_code"] = allocation["proposal_code"]
        row = insert_audited(
            store,
            "followup_requests",
            "followup_request",
            values,
            actor,
            event=event_code,
            telescope=telescope_code,
            requested_minutes=values["requested_minutes"],
            expires_at=values["expires_at"],
        )
        return enrich_followup(row, parse_as_of(None))


def get_followup(store: Store, code: str, *, as_of: str | None = None) -> Row:
    row = store.fetch("followup_requests", v.require_code(code), "followup_request")
    return enrich_followup(row, parse_as_of(as_of))


def list_followups(
    store: Store,
    page: rc.Page | None = None,
    *,
    as_of: str | None = None,
    expired_only: bool = False,
    **given: object,
) -> tuple[list[Row], int]:
    """Paged requests with derived expiry; ``expired_only`` filters in SQL."""
    moment = parse_as_of(as_of)
    if expired_only:
        # Derived-expiry filter as a set-based query, not a page filter.
        status = page.status if page else None
        if status is not None:
            status = v.require_choice(status, FOLLOWUP_STATUSES, "status")
        limit, offset = rc.page_bounds(page.limit if page else 100, page.offset if page else 0)
        rows, total = rc.paged_table(
            store,
            "followup_requests",
            where=(
                "WHERE status IN ('requested', 'approved') AND expires_at <= :as_of "
                "AND (:status IS NULL OR status = :status)"
            ),
            params={"as_of": v.format_datetime(moment), "status": status},
            order_by="expires_at, code",
            page=(limit, offset),
        )
        return [enrich_followup(row, moment) for row in rows], total
    lister_fn = lister(
        "followup_requests",
        FOLLOWUP_STATUSES,
        ("code", "notes"),
        filters=(
            ("event_code", None),
            ("proposal_code", None),
            ("telescope_code", None),
            ("requested_by", "text64"),
        ),
        parent=("event_code", "transient_events", "transient_event"),
    )
    rows, total = lister_fn(store, page, **given)
    return [enrich_followup(row, moment) for row in rows], total


def _decide(
    store: Store,
    *,
    actor: str,
    code: str,
    target: str,
    at: str | None,
    reason: str = "",
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    moment = parse_as_of(at)
    with store.transaction():
        request = store.fetch("followup_requests", code, "followup_request")
        if request["status"] != "requested":
            raise state(
                "invalid_transition",
                f"followup request {code} is {request['status']}; "
                f"only a requested follow-up can be {target}",
            )
        if actor == request["requested_by"]:
            raise denied(
                "followup_segregation",
                f"actor {actor} requested follow-up {code}; "
                "approval/decline must come from a different actor",
            )
        if v.parse_datetime(str(request["expires_at"]), "expires_at") <= moment:
            raise state(
                "followup_expired",
                f"follow-up {code} expired at {request['expires_at']}; "
                "expire it instead of deciding",
            )
        values: dict[str, object] = {
            "status": target,
            "decided_at": v.format_datetime(moment),
        }
        if target == "approved":
            values["approved_by"] = actor
        else:
            values["decline_reason"] = v.require_text(reason, "reason")
        rc.update_row(store, "followup_requests", code, values)
        store.audit(
            actor,
            f"followup_request.{target}",
            "followup_request",
            code,
            requested_by=request["requested_by"],
            decided_at=values["decided_at"],
            reason=values.get("decline_reason", ""),
        )
        return enrich_followup(store.fetch("followup_requests", code, "followup_request"), moment)


def approve_followup(store: Store, *, actor: str, code: str, at: str | None = None) -> Row:
    return _decide(store, actor=actor, code=code, target="approved", at=at)


def decline_followup(
    store: Store, *, actor: str, code: str, reason: str, at: str | None = None
) -> Row:
    return _decide(store, actor=actor, code=code, target="declined", at=at, reason=reason)


def expire_followup(store: Store, *, actor: str, code: str, at: str | None = None) -> Row:
    """Store ``expired`` for a requested/approved request past expiry."""
    actor, code = v.require_actor_code(actor, code)
    moment = parse_as_of(at)
    with store.transaction():
        request = store.fetch("followup_requests", code, "followup_request")
        if request["status"] not in FOLLOWUP_EXPIRABLE_STATUSES:
            raise state(
                "invalid_transition",
                f"followup request {code} is {request['status']}; it cannot expire",
            )
        if v.parse_datetime(str(request["expires_at"]), "expires_at") > moment:
            raise state(
                "followup_not_expired",
                f"follow-up {code} expires at {request['expires_at']}, "
                f"after {v.format_datetime(moment)}",
            )
        rc.update_row(store, "followup_requests", code, {"status": "expired"})
        store.audit(
            actor,
            "followup_request.expired",
            "followup_request",
            code,
            **{"from": request["status"]},
            expires_at=request["expires_at"],
        )
        return enrich_followup(store.fetch("followup_requests", code, "followup_request"), moment)


def complete_followup(
    store: Store, *, actor: str, code: str, completed_at: str | None = None
) -> Row:
    """Mark a scheduled follow-up completed at an explicit instant."""
    actor, code = v.require_actor_code(actor, code)
    moment = parse_as_of(completed_at)
    with store.transaction():
        request = store.fetch("followup_requests", code, "followup_request")
        if request["status"] != "scheduled":
            raise state(
                "invalid_transition",
                f"followup request {code} is {request['status']}; "
                "only a scheduled follow-up can complete",
            )
        run = store.fetch("observing_runs", str(request["run_code"]), "run")
        if moment < v.parse_datetime(str(run["starts_at"]), "starts_at"):
            raise conflict(
                "followup_completed_before_run",
                f"completed_at {v.format_datetime(moment)} is before run "
                f"{run['code']} starts at {run['starts_at']}",
            )
        rc.update_row(
            store,
            "followup_requests",
            code,
            {"status": "completed", "completed_at": v.format_datetime(moment)},
        )
        store.audit(
            actor,
            "followup_request.completed",
            "followup_request",
            code,
            run=request["run_code"],
            completed_at=v.format_datetime(moment),
        )
        return enrich_followup(store.fetch("followup_requests", code, "followup_request"), moment)
