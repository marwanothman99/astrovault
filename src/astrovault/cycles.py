"""Observing cycles: the windows in which proposals compete for time.

A cycle moves ``draft -> open -> review -> closed`` (it may also be closed
early from draft or open). Proposals are submitted while the cycle is open,
reviewed and decided while it is in review, and a closed cycle accepts no
new proposals. ``min_reviews`` is the review quorum a decision requires and
``max_requested_hours`` caps what any single proposal may ask for. Hours
are accepted as decimal text and stored as exact integer minutes.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import CYCLE_STATUSES, CYCLE_TRANSITIONS
from astrovault.errors import ValidationError
from astrovault.store import Row, Store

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
    max_requested_hours: str | int | None = None,
    max_requested_minutes: int | None = None,
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    starts = v.parse_date(starts_on, "starts_on")
    ends = v.parse_date(ends_on, "ends_on")
    if ends < starts:
        raise ValidationError(
            f"ends_on {ends.isoformat()} is before starts_on {starts.isoformat()}",
            code="invalid_date_range",
        )
    values: dict[str, object] = {
        "code": code,
        "name": v.require_text(name, "name"),
        "starts_on": starts.isoformat(),
        "ends_on": ends.isoformat(),
        "status": "draft",
        "min_reviews": v.require_int(
            min_reviews, "min_reviews", minimum=1, maximum=MAX_MIN_REVIEWS
        ),
        "max_requested_minutes": v.require_int(
            v.resolve_exact_unit(
                max_requested_hours,
                max_requested_minutes,
                v.parse_hours_to_minutes,
                "max_requested_hours",
            ),
            "max_requested_minutes",
            minimum=1,
            maximum=MAX_CYCLE_MINUTES,
        ),
    }
    with store.transaction():
        rc.ensure_absent(store, "observing_cycles", code, "cycle")
        rc.insert_row(store, "observing_cycles", values)
        store.audit(actor, "cycle.create", "cycle", code, {"name": values["name"]})
        return store.fetch("observing_cycles", code, "cycle")


def get_cycle(store: Store, code: str) -> Row:
    return store.fetch("observing_cycles", v.require_code(code), "cycle")


def list_cycles(store: Store, page: rc.Page | None = None) -> tuple[list[Row], int]:
    return rc.list_entities(
        store,
        "observing_cycles",
        statuses=CYCLE_STATUSES,
        search_columns=("code", "name"),
        page=page,
    )


def set_cycle_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    return rc.set_status(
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
