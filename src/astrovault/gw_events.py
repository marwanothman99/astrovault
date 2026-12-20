"""Gravitational-wave events: declared alerts and their summary.

One row is one alert: the external identifier the pipeline issued,
the detection instant, and the exact quantities the alert stated.
The external identifier is unique and does not update to a
different alert's identifier -- a corrected identifier is allowed
only while no other event holds it, because two rows claiming one
alert would split its tiles and campaigns between them. Status
moves through its own lifecycle command; quantity corrections go
through update, which re-validates the classification sum on the
merged row, so raising one class past the residual is refused
even though the stated correction alone looked legal.

The summary report gathers what an operator asks about one event:
the event itself with derived classification figures, how much
probability its active tiles claim, how many counterpart
candidates stand in each state, and how many campaigns are chasing
it. Every figure derives from the child tables at read time;
nothing is stored twice.

Why the detection instant may correct
------------------------------------
Alert pipelines revise merger times by seconds to minutes as
parameter estimation settles, and counterpart coincidence and
campaign latency both measure from the detection instant. Refusing
the correction would freeze a known-wrong origin into every
derived figure; allowing it, audited with the changed field names,
keeps the derivation honest and the change visible.

Retraction keeps the children
----------------------------
Retracting an event does not cascade to tiles, candidates, or
campaigns. The telescope time was spent, the candidates were
vetted, and deleting or silently closing them would rewrite the
night's history. New declarations against a retracted event are
refused by the child registries, which is where the refusal
belongs: history stands, new work does not start.

Summary figures derive, never accumulate
----------------------------------------
Tile probability, candidate counts, and campaign counts are read
from the child tables on every summary. A stored counter would be
wrong in exactly the cases that matter: a superseded tile, a
rejected candidate reinstated, a campaign cancelled and replanned.
Deriving keeps one source of truth per fact at the cost of a
handful of indexed counts.

The code is the network's name, the external id is the pipeline's
----------------------------------------------------------------
Operators type the code; circulars cite the external identifier.
Keeping both, with the external identifier unique and searchable,
means an alert pasted from a circular finds its row without the
network surrendering its own naming to a pipeline's scheme.
Reading an event summary
------------------------
The summary answers the first questions a duty astronomer asks
when an alert lands: how much of the sky map is declared, how
much probability the active tiles claim, how many candidates are
waiting on vetting, and whether a campaign is already chasing
the event. Tile probability and its unmapped residual sit side
by side because a map claiming forty percent and a map claiming
ninety-eight ask for different nights: the first wants more
tiles declared from a revised localisation, the second wants
telescopes pointed. Candidate counts split by status because a
confirmed counterpart closes the search while a pile of
unvetted candidates is work still owed. Campaign counts split
the same way: an active campaign means somebody already owns
the response, and a second campaign declared in ignorance
splits the same telescopes across two plans.

Corrections and the audit trail
-------------------------------
Alert circulars revise themselves: distances shrink, class
probabilities move, a terrestrial probability that started at
five percent can end at ninety. Corrections therefore re-state
quantities on the same record rather than declaring a second
event, and the merged row is re-validated whole, because a
correction that is legal alone can still push the classification
sum past certainty beside the probabilities it did not touch.
The external identifier may also be corrected when a pipeline
renames its alert, but uniqueness is re-checked against every
other event, so two records can never claim one alert by
editing their way into the collision. Every correction audits
the sorted field names it changed, which is enough to replay
what an operator believed at each hour without storing a second
copy of the alert.

"""

from __future__ import annotations

from typing import Any

from astrovault import validation_text as vt
from astrovault import vocab_gw as vg
from astrovault.errors import conflict
from astrovault.exact_quantities import reject_unknown_fields
from astrovault.gw_common import (
    EVENT_QUANTITY_FIELDS,
    check_probability_sum,
    enrich_gw_event,
    event_quantities,
)
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.registry_write import add_notes_change, coded_values, field_updater, require_changes
from astrovault.store import Row, Store
from astrovault.validation_dates import format_datetime, parse_datetime

_insert = inserter("gw_events", "gw_event", enrich=enrich_gw_event)
_update = field_updater("gw_events", "gw_event")
get_gw_event, list_gw_events, set_gw_event_status = entity_shapes(
    "gw_events",
    "gw_event",
    vg.GW_STATUSES,
    vg.GW_TRANSITIONS,
    ("code", "external_id", "notes"),
    enrich=enrich_gw_event,
)


def _require_external_id_free(store: Store, external_id: str, *, exclude_code: str) -> None:
    holder = store.query_one(
        "SELECT code FROM gw_events WHERE external_id = ? AND code <> ?",
        (external_id, exclude_code),
    )
    if holder is not None:
        raise conflict(
            "gw_external_id_exists",
            f"external_id {external_id} already belongs to gw event {holder['code']}",
        )


def create_gw_event(
    store: Store,
    *,
    actor: str,
    code: str,
    external_id: str,
    detected_at: str,
    status: str = "candidate",
    notes: str = "",
    **quantities: Any,
) -> Row:
    """Declare one gravitational-wave event, audited."""
    actor, code = vt.require_actor_code(actor, code)
    reject_unknown_fields(quantities, EVENT_QUANTITY_FIELDS)
    resolved = event_quantities(quantities, partial=False)
    check_probability_sum(resolved)
    values = coded_values(
        code,
        status=vt.require_choice(status, vg.GW_STATUSES, "status"),
        external_id=vt.require_text(external_id, "external_id", max_length=128),
        detected_at=format_datetime(parse_datetime(detected_at, "detected_at")),
        notes=vt.optional_text(notes, "notes"),
        **resolved,
    )
    with store.transaction():
        _require_external_id_free(store, str(values["external_id"]), exclude_code=code)
        return _insert(
            store,
            values,
            actor,
            external_id=values["external_id"],
            detected_at=values["detected_at"],
        )


def update_gw_event(
    store: Store,
    *,
    actor: str,
    code: str,
    external_id: str | None = None,
    detected_at: str | None = None,
    notes: str | None = None,
    **quantities: Any,
) -> Row:
    """Correct the identifier, detection instant, or quantities.

    The classification sum is re-validated on the merged row, and a
    corrected external identifier must not collide with another
    event. Status moves through its own lifecycle command.
    """
    actor, code = vt.require_actor_code(actor, code)
    reject_unknown_fields(quantities, EVENT_QUANTITY_FIELDS)
    changes: dict[str, Any] = dict(event_quantities(quantities, partial=True))
    if external_id is not None:
        changes["external_id"] = vt.require_text(external_id, "external_id", max_length=128)
    if detected_at is not None:
        changes["detected_at"] = format_datetime(parse_datetime(detected_at, "detected_at"))
    add_notes_change(changes, notes)
    require_changes(changes)
    with store.transaction():
        event = store.fetch("gw_events", code, "gw_event")
        merged = {**event, **changes}
        check_probability_sum(merged)
        if "external_id" in changes:
            _require_external_id_free(store, str(changes["external_id"]), exclude_code=code)
        row = _update(store, actor, code, changes)
        return enrich_gw_event(row)


def gw_event_summary(store: Store, code: str) -> dict[str, Any]:
    """One event with tile, candidate, and campaign counts derived."""
    event = get_gw_event(store, code)
    counts = store.query_one(
        "SELECT "
        "(SELECT COUNT(*) FROM skymap_tiles WHERE gw_event_code = ?) AS tiles, "
        "(SELECT COUNT(*) FROM skymap_tiles WHERE gw_event_code = ? "
        "AND status = 'active') AS active_tiles, "
        "(SELECT COALESCE(SUM(probability_bps), 0) FROM skymap_tiles "
        "WHERE gw_event_code = ? AND status = 'active') AS tile_probability_bps, "
        "(SELECT COUNT(*) FROM counterpart_candidates WHERE gw_event_code = ?) "
        "AS counterpart_candidates, "
        "(SELECT COUNT(*) FROM counterpart_candidates WHERE gw_event_code = ? "
        "AND status = 'candidate') AS candidate_counterparts, "
        "(SELECT COUNT(*) FROM counterpart_candidates WHERE gw_event_code = ? "
        "AND status = 'confirmed') AS confirmed_counterparts, "
        "(SELECT COUNT(*) FROM counterpart_candidates WHERE gw_event_code = ? "
        "AND status = 'rejected') AS rejected_counterparts, "
        "(SELECT COUNT(*) FROM gw_campaigns WHERE gw_event_code = ?) AS campaigns, "
        "(SELECT COUNT(*) FROM gw_campaigns WHERE gw_event_code = ? "
        "AND status = 'active') AS active_campaigns",
        (code,) * 9,
    )
    assert counts is not None  # noqa: S101 - aggregate always returns one row
    figures = {key: int(value) for key, value in counts.items()}
    figures["unmapped_probability_bps"] = 10_000 - figures["tile_probability_bps"]
    return {"gw_event": event, **figures}
