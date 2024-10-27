"""Observing cycles: the windows in which proposals compete for time.

A cycle moves ``draft -> open -> review -> closed`` (it may also be closed
early from draft or open). Proposals are submitted while the cycle is open,
reviewed and decided while it is in review, and a closed cycle accepts no
new proposals. ``min_reviews`` is the review quorum a decision requires,
``max_requested_hours`` caps what any single proposal may ask for, and
``proprietary_months`` is the default data-rights embargo (see
``data_rights.py``). Hours
are accepted as decimal text and stored as exact integer minutes.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import CYCLE_STATUSES, CYCLE_TRANSITIONS
from astrovault.errors import ValidationError
from astrovault.registry_shapes import getter, insert_audited, lister, status_setter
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
    proprietary_months: int = 12,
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
        "proprietary_months": v.require_int(
            proprietary_months, "proprietary_months", minimum=0, maximum=120
        ),
    }
    with store.transaction():
        rc.ensure_absent(store, "observing_cycles", code, "cycle")
        return insert_audited(
            store, "observing_cycles", "cycle", values, actor=actor, detail={"name": values["name"]}
        )


get_cycle = getter("observing_cycles", "cycle")


list_cycles = lister("observing_cycles", CYCLE_STATUSES, ("code", "name"))


set_cycle_status = status_setter("observing_cycles", "cycle", CYCLE_STATUSES, CYCLE_TRANSITIONS)
