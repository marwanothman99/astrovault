"""Observing cycles: the windows in which proposals compete for time.

A cycle moves ``draft -> open -> review -> closed`` (it may also be closed
early from draft or open). Proposals are submitted while the cycle is open,
reviewed and decided while it is in review, and a closed cycle accepts no
new proposals. ``min_reviews`` is the review quorum a decision requires and
``max_requested_hours`` caps what any single proposal may ask for. Hours
are accepted as decimal text and stored as exact integer minutes.
"""

from __future__ import annotations

from astrovault.declarations import CYCLE_STATUSES, CYCLE_TRANSITIONS
from astrovault.errors import ValidationError
from astrovault.registry_common import Page, ensure_absent, list_entities, now_text, set_status
from astrovault.store import Row, Store
from astrovault.validation import (
    parse_date,
    parse_hours_to_minutes,
    require_actor,
    require_code,
    require_int,
    require_text,
)

MAX_MIN_REVIEWS = 20
MAX_CYCLE_MINUTES = 100_000 * 60


def create_cycle(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    starts_on: str,
    ends_on: str,
    min_reviews: int = 2,
    max_requested_hours: str | int,
) -> Row:
    actor = require_actor(actor)
    code = require_code(code)
    starts = parse_date(starts_on, "starts_on")
    ends = parse_date(ends_on, "ends_on")
    if ends < starts:
        raise ValidationError(
            f"ends_on {ends.isoformat()} is before starts_on {starts.isoformat()}",
            code="invalid_date_range",
        )
    values = (
        code,
        require_text(name, "name"),
        starts.isoformat(),
        ends.isoformat(),
        require_int(min_reviews, "min_reviews", minimum=1, maximum=MAX_MIN_REVIEWS),
        require_int(
            parse_hours_to_minutes(max_requested_hours, "max_requested_hours"),
            "max_requested_minutes",
            minimum=1,
            maximum=MAX_CYCLE_MINUTES,
        ),
    )
    with store.transaction():
        ensure_absent(store, "observing_cycles", code, "cycle")
        stamp = now_text()
        store.conn.execute(
            "INSERT INTO observing_cycles(code, name, starts_on, ends_on, status, "
            "min_reviews, max_requested_minutes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'draft', ?, ?, ?, ?)",
            (*values, stamp, stamp),
        )
        store.audit(actor, "cycle.create", "cycle", code, {"name": values[1]})
        return store.fetch("observing_cycles", code, "cycle")


def get_cycle(store: Store, code: str) -> Row:
    return store.fetch("observing_cycles", require_code(code), "cycle")


def list_cycles(store: Store, page: Page | None = None) -> tuple[list[Row], int]:
    return list_entities(
        store,
        "observing_cycles",
        statuses=CYCLE_STATUSES,
        search_columns=("code", "name"),
        page=page,
    )


def set_cycle_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    return set_status(
        store,
        actor=actor,
        table="observing_cycles",
        label="cycle",
        code=code,
        status=status,
        statuses=CYCLE_STATUSES,
        transitions=CYCLE_TRANSITIONS,
        audit_action="cycle.status",
    )
