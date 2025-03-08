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
from functools import partial

from astrovault import registry_common as rc
from astrovault.allocations import fetch_allocation, require_allocation_telescope
from astrovault.declarations_engineering import (
    FOLLOWUP_EXPIRABLE_STATUSES,
    FOLLOWUP_STATUSES,
)
from astrovault.errors import conflict, state
from astrovault.instruments import require_mounted_instrument
from astrovault.registry_shapes import inserter, lister
from astrovault.store import Row, Store
from astrovault.telescopes import require_live_telescope
from astrovault.validation_dates import (
    format_datetime,
    parse_datetime,
    require_minute_aligned,
    utc_now,
)
from astrovault.validation_numbers import (
    optional_id,
    require_int,
)
from astrovault.validation_text import (
    optional_codes,
    optional_text,
    require_actor_code,
    require_choice,
    require_code,
    require_codes,
    require_segregated,
    require_text,
)

MAX_REQUESTED_MINUTES = 1440


def parse_as_of(as_of: str | None) -> datetime:
    if as_of is None:
        return utc_now().replace(second=0, microsecond=0)
    return parse_datetime(as_of, "as_of")


def fetch_request(store: Store, code: str) -> Row:
    """One follow-up request by code, or the typed not-found error."""
    return store.fetch("followup_requests", code, "followup_request")


def enrich_followup(row: Row, as_of: datetime) -> Row:
    expires = parse_datetime(str(row["expires_at"]), "expires_at")
    row["is_expired"] = row["status"] in FOLLOWUP_EXPIRABLE_STATUSES and expires <= as_of
    row["expired_as_of"] = format_datetime(as_of)
    return row


_insert = inserter("followup_requests", "followup_request")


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
    actor, code = require_actor_code(actor, code)
    event_code, telescope_code = require_codes(
        event_code=event_code,
        telescope_code=telescope_code,
    )
    proposal_code, instrument_code = optional_codes(
        proposal_code=proposal_code,
        instrument_code=instrument_code,
    )
    allocation_id = optional_id(allocation_id, "allocation_id")
    expires = require_minute_aligned(parse_datetime(expires_at, "expires_at"), "expires_at")
    values = rc.coded_values(
        code,
        status="requested",
        event_code=event_code,
        proposal_code=proposal_code,
        allocation_id=allocation_id,
        telescope_code=telescope_code,
        instrument_code=instrument_code,
        requested_minutes=require_int(
            requested_minutes, "requested_minutes", minimum=1, maximum=MAX_REQUESTED_MINUTES
        ),
        requested_by=actor,
        expires_at=format_datetime(expires),
        notes=optional_text(notes, "notes"),
    )
    with store.transaction():
        event = store.fetch("transient_events", event_code, "transient_event")
        if event["status"] in ("closed", "rejected"):
            raise state(
                "transient_event_closed",
                f"transient event {event_code} is {event['status']}; "
                "it takes no follow-up requests",
            )
        discovered = parse_datetime(str(event["discovered_at"]), "discovered_at")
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
        row = _insert(
            store,
            values,
            actor,
            event=event_code,
            telescope=telescope_code,
            requested_minutes=values["requested_minutes"],
            expires_at=values["expires_at"],
        )
        return enrich_followup(row, parse_as_of(None))


def get_followup(store: Store, code: str, *, as_of: str | None = None) -> Row:
    row = fetch_request(store, require_code(code))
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
            status = require_choice(status, FOLLOWUP_STATUSES, "status")
        limit, offset = rc.page_bounds(page.limit if page else 100, page.offset if page else 0)
        rows, total = rc.paged_table(
            store,
            "followup_requests",
            where=(
                "WHERE status IN ('requested', 'approved') AND expires_at <= :as_of "
                "AND (:status IS NULL OR status = :status)"
            ),
            params={"as_of": format_datetime(moment), "status": status},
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


_apply = partial(rc.apply_update, table="followup_requests", label="followup_request")


def _decide(
    store: Store,
    *,
    actor: str,
    code: str,
    target: str,
    at: str | None,
    reason: str = "",
) -> Row:
    actor, code = require_actor_code(actor, code)
    moment = parse_as_of(at)
    with store.transaction():
        request = fetch_request(store, code)
        if request["status"] != "requested":
            raise state(
                "invalid_transition",
                f"followup request {code} is {request['status']}; "
                f"only a requested follow-up can be {target}",
            )
        require_segregated(
            actor,
            request["requested_by"],
            "followup_segregation",
            f"actor {actor} requested follow-up {code}; "
            "approval/decline must come from a different actor",
        )
        if parse_datetime(str(request["expires_at"]), "expires_at") <= moment:
            raise state(
                "followup_expired",
                f"follow-up {code} expired at {request['expires_at']}; "
                "expire it instead of deciding",
            )
        values: dict[str, object] = {
            "status": target,
            "decided_at": format_datetime(moment),
        }
        if target == "approved":
            values["approved_by"] = actor
        else:
            values["decline_reason"] = require_text(reason, "reason")
        return enrich_followup(
            _apply(
                store,
                actor,
                code,
                values,
                f"followup_request.{target}",
                {
                    "requested_by": request["requested_by"],
                    "decided_at": values["decided_at"],
                    "reason": values.get("decline_reason", ""),
                },
            ),
            moment,
        )


def approve_followup(store: Store, *, actor: str, code: str, at: str | None = None) -> Row:
    return _decide(store, actor=actor, code=code, target="approved", at=at)


def decline_followup(
    store: Store, *, actor: str, code: str, reason: str, at: str | None = None
) -> Row:
    return _decide(store, actor=actor, code=code, target="declined", at=at, reason=reason)


def expire_followup(store: Store, *, actor: str, code: str, at: str | None = None) -> Row:
    """Store ``expired`` for a requested/approved request past expiry."""
    actor, code = require_actor_code(actor, code)
    moment = parse_as_of(at)
    with store.transaction():
        request = fetch_request(store, code)
        if request["status"] not in FOLLOWUP_EXPIRABLE_STATUSES:
            raise state(
                "invalid_transition",
                f"followup request {code} is {request['status']}; it cannot expire",
            )
        if parse_datetime(str(request["expires_at"]), "expires_at") > moment:
            raise state(
                "followup_not_expired",
                f"follow-up {code} expires at {request['expires_at']}, "
                f"after {format_datetime(moment)}",
            )
        detail = {"from": request["status"], "expires_at": request["expires_at"]}
        return enrich_followup(
            _apply(store, actor, code, {"status": "expired"}, "followup_request.expired", detail),
            moment,
        )


def complete_followup(
    store: Store, *, actor: str, code: str, completed_at: str | None = None
) -> Row:
    """Mark a scheduled follow-up completed at an explicit instant."""
    actor, code = require_actor_code(actor, code)
    moment = parse_as_of(completed_at)
    with store.transaction():
        request = fetch_request(store, code)
        if request["status"] != "scheduled":
            raise state(
                "invalid_transition",
                f"followup request {code} is {request['status']}; "
                "only a scheduled follow-up can complete",
            )
        run = store.fetch("observing_runs", str(request["run_code"]), "run")
        if moment < parse_datetime(str(run["starts_at"]), "starts_at"):
            raise conflict(
                "followup_completed_before_run",
                f"completed_at {format_datetime(moment)} is before run "
                f"{run['code']} starts at {run['starts_at']}",
            )
        stamp = format_datetime(moment)
        values = {"status": "completed", "completed_at": stamp}
        detail = {"run": request["run_code"], "completed_at": stamp}
        return enrich_followup(
            _apply(store, actor, code, values, "followup_request.completed", detail), moment
        )
