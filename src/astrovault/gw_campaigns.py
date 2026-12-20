"""Follow-up campaigns: telescopes assigned, runs linked.

One campaign is the network's organised response to one event:
telescopes assigned to it, observing runs linked into it, a target
covered probability, and an optional window. Assignment is a
declaration that a telescope is part of the response; linking a
run is a statement that the run's minutes belong to this event.
A run links into at most one campaign, its telescope must be
assigned to that campaign, and a named tile must belong to the
campaign's event -- three checks that keep coverage attribution
from quietly crediting another event's sky or another telescope's
night.

A linked follow-up request ties the campaign to the existing
target-of-opportunity machinery: the request must be for the same
telescope as the run, and if it already scheduled a run, that run
must be the linked one. The transient behind the request is then
reachable from the campaign, which is how a counterpart candidate
and the run that imaged it meet in one record.

Campaigns for a retracted event are refused, as are new
assignments and links into completed or cancelled campaigns:
history stands, new work does not start. Unassigning a telescope
with linked runs is refused for the same reason -- the runs'
coverage attribution names the assignment.

Why campaigns are separate from follow-up requests
--------------------------------------------------
A follow-up request is one telescope asking for minutes against
one transient, with segregated approval and expiry. A campaign is
the event-level response across telescopes and nights, measured
in covered probability. Collapsing them would force either the
approval machinery to understand sky maps or the campaign to
understand allocations; linking them keeps each honest.
Assignment is a promise
-----------------------
Assigning a telescope to a campaign promises its night to this
event ahead of the survey queue, which is why assignment is
scheduling work rather than registry bookkeeping. A telescope
may serve several campaigns on paper -- alerts do not queue
politely -- but a linked run belongs to exactly one campaign,
because its minutes covered one sky map. Unassignment is
refused once the telescope has linked runs in the campaign:
removing the assignment would orphan the coverage those runs
earned and rewrite who was responsible for the response. The
honest way to stand a telescope down is to leave the assignment
standing and link no further runs; the record then shows both
the promise and the point where it stopped being kept.

Windows and targets
-------------------
A campaign window states when the response is planned to run,
and both ends are required together because a start without an
end is a hope, not a window. The target probability is the
campaign's own contract, set when the campaign is declared and
correctable as the map revises; coverage is judged against it
exactly, in basis points, so a campaign at eighty-nine percent
against a ninety target reports partial rather than rounding
itself complete. Completing a campaign does not require the
target to be met -- weather and daylight end campaigns the map
did not -- but the coverage report keeps stating the shortfall
beside the completed status.

"""

from __future__ import annotations

from typing import Any

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_gw as vg
from astrovault.errors import conflict, refuse, state
from astrovault.exact_quantities import format_bps_percent, reject_unknown_fields, stated
from astrovault.gw_common import probability_quantity, require_event_accepting
from astrovault.registry_shapes import child_lister, entity_shapes, inserter
from astrovault.registry_write import (
    add_notes_change,
    coded_values,
    field_updater,
    insert_row,
    now_text,
    require_changes,
)
from astrovault.store import Row, Store
from astrovault.telescopes import require_live_telescope
from astrovault.validation_dates import format_datetime, parse_time_window

CAMPAIGN_QUANTITY_FIELDS = ("target_probability_percent", "target_probability_bps")


def enrich_campaign(row: Row) -> Row:
    row["target_probability_percent"] = format_bps_percent(int(row["target_probability_bps"]))
    return row


_insert = inserter("gw_campaigns", "gw_campaign", enrich=enrich_campaign)
_update = field_updater("gw_campaigns", "gw_campaign")
get_campaign, list_campaigns, set_campaign_status = entity_shapes(
    "gw_campaigns",
    "gw_campaign",
    vg.CAMPAIGN_STATUSES,
    vg.CAMPAIGN_TRANSITIONS,
    ("code", "name", "notes"),
    enrich=enrich_campaign,
    filters=(("gw_event_code", None),),
    parent=("gw_event_code", "gw_events", "gw_event"),
)


def _target_bps(quantities: dict[str, Any], *, partial: bool) -> int | None:
    if partial and not stated(quantities, *CAMPAIGN_QUANTITY_FIELDS):
        return None
    if not stated(quantities, *CAMPAIGN_QUANTITY_FIELDS):
        return vg.DEFAULT_TARGET_PROBABILITY_BPS
    return vn.require_int(
        probability_quantity(quantities, "target_probability"),
        "target_probability_bps",
        minimum=vg.MIN_TARGET_PROBABILITY_BPS,
        maximum=vg.MAX_TARGET_PROBABILITY_BPS,
    )


def _window(starts_at: str | None, ends_at: str | None) -> tuple[str | None, str | None]:
    if starts_at is None and ends_at is None:
        return None, None
    if starts_at is None or ends_at is None:
        raise refuse("campaign_window_incomplete", "give both starts_at and ends_at, or neither")
    starts, ends, _minutes = parse_time_window(
        starts_at, ends_at, max_minutes=60 * 24 * 365, noun="campaign"
    )
    return format_datetime(starts), format_datetime(ends)


def create_campaign(
    store: Store,
    *,
    actor: str,
    code: str,
    gw_event_code: str,
    name: str,
    starts_at: str | None = None,
    ends_at: str | None = None,
    status: str = "planned",
    notes: str = "",
    **quantities: Any,
) -> Row:
    """Declare one follow-up campaign for an event, audited."""
    actor, code, gw_event_code = vt.require_actor_codes(
        actor, code=code, gw_event_code=gw_event_code
    )
    reject_unknown_fields(quantities, CAMPAIGN_QUANTITY_FIELDS)
    starts, ends = _window(starts_at, ends_at)
    values = coded_values(
        code,
        status=vt.require_choice(status, vg.CAMPAIGN_STATUSES, "status"),
        gw_event_code=gw_event_code,
        name=vt.require_text(name, "name"),
        target_probability_bps=_target_bps(quantities, partial=False),
        starts_at=starts,
        ends_at=ends,
        notes=vt.optional_text(notes, "notes"),
    )
    with store.transaction():
        require_event_accepting(store, gw_event_code, "campaigns")
        return _insert(store, values, actor, gw_event=gw_event_code)


def update_campaign(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str | None = None,
    starts_at: str | None = None,
    ends_at: str | None = None,
    clear_window: bool = False,
    notes: str | None = None,
    **quantities: Any,
) -> Row:
    """Correct name, target, or window; the event never updates."""
    actor, code = vt.require_actor_code(actor, code)
    reject_unknown_fields(quantities, CAMPAIGN_QUANTITY_FIELDS)
    changes: dict[str, Any] = {}
    target = _target_bps(quantities, partial=True)
    if target is not None:
        changes["target_probability_bps"] = target
    if name is not None:
        changes["name"] = vt.require_text(name, "name")
    if clear_window and (starts_at is not None or ends_at is not None):
        raise refuse("ambiguous_quantity", "give only one of a window or clear_window")
    if clear_window:
        changes["starts_at"] = None
        changes["ends_at"] = None
    elif starts_at is not None or ends_at is not None:
        starts, ends = _window(starts_at, ends_at)
        changes["starts_at"] = starts
        changes["ends_at"] = ends
    add_notes_change(changes, notes)
    require_changes(changes)
    with store.transaction():
        store.fetch("gw_campaigns", code, "gw_campaign")
        row = _update(store, actor, code, changes)
        return enrich_campaign(row)


def require_open_campaign(store: Store, code: str) -> Row:
    campaign = store.fetch("gw_campaigns", code, "gw_campaign")
    if campaign["status"] in ("completed", "cancelled"):
        raise state(
            "gw_campaign_closed",
            f"gw campaign {code} is {campaign['status']}; it takes no new work",
        )
    return campaign


def assign_telescope(store: Store, *, actor: str, code: str, telescope_code: str) -> dict[str, Any]:
    """Assign a live telescope to an open campaign, audited."""
    actor, code, telescope_code = vt.require_actor_codes(
        actor, code=code, telescope_code=telescope_code
    )
    with store.transaction():
        require_open_campaign(store, code)
        require_live_telescope(store, telescope_code)
        existing = store.query_one(
            "SELECT campaign_code FROM gw_campaign_telescopes "
            "WHERE campaign_code = ? AND telescope_code = ?",
            (code, telescope_code),
        )
        if existing is not None:
            raise conflict(
                "campaign_telescope_assigned",
                f"telescope {telescope_code} is already assigned to campaign {code}",
            )
        insert_row(
            store,
            "gw_campaign_telescopes",
            {
                "campaign_code": code,
                "telescope_code": telescope_code,
                "assigned_by": actor,
                "assigned_at": now_text(),
            },
            stamp_created=False,
            stamp_updated=False,
        )
        store.audit_action(actor, "gw_campaign.assign_telescope", code, telescope=telescope_code)
    return {"campaign_code": code, "telescope_code": telescope_code, "assigned": True}


def unassign_telescope(
    store: Store, *, actor: str, code: str, telescope_code: str
) -> dict[str, Any]:
    """Remove an assignment with no linked runs, audited."""
    actor, code, telescope_code = vt.require_actor_codes(
        actor, code=code, telescope_code=telescope_code
    )
    with store.transaction():
        store.fetch("gw_campaigns", code, "gw_campaign")
        existing = store.query_one(
            "SELECT campaign_code FROM gw_campaign_telescopes "
            "WHERE campaign_code = ? AND telescope_code = ?",
            (code, telescope_code),
        )
        if existing is None:
            raise state(
                "campaign_telescope_not_assigned",
                f"telescope {telescope_code} is not assigned to campaign {code}",
            )
        linked = store.query_one(
            "SELECT COUNT(*) AS n FROM gw_campaign_observations o "
            "JOIN observing_runs r ON r.code = o.run_code "
            "WHERE o.campaign_code = ? AND r.telescope_code = ?",
            (code, telescope_code),
        )
        assert linked is not None  # noqa: S101 - aggregate always returns one row
        if int(linked["n"]):
            raise state(
                "campaign_telescope_has_runs",
                f"telescope {telescope_code} has linked runs in campaign {code}; "
                "it cannot be unassigned",
            )
        store.conn.execute(
            "DELETE FROM gw_campaign_telescopes " "WHERE campaign_code = ? AND telescope_code = ?",
            (code, telescope_code),
        )
        store.audit_action(actor, "gw_campaign.unassign_telescope", code, telescope=telescope_code)
    return {"campaign_code": code, "telescope_code": telescope_code, "assigned": False}


def list_campaign_telescopes(
    store: Store, code: str, *, limit: int = 100, offset: int = 0
) -> tuple[list[Row], int]:
    """Telescopes assigned to one campaign, paged."""
    code = vt.require_code(code)
    store.fetch("gw_campaigns", code, "gw_campaign")
    lister_fn = child_lister("gw_campaign_telescopes", "telescope_code", (("campaign_code", None),))
    return lister_fn(store, limit, offset, campaign_code=code)
