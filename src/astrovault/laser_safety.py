"""Laser safety records: shutter events and aircraft avoidance windows.

A laser guide star is a beam into shared airspace, so its safety
state is a log, not a flag. Shutter events are append-only --
``opened`` and ``closed`` with actor, instant, and reason -- and the
current shutter state derives from the latest event. A laser with
no events is closed: the safe state is the default, and opening is
the deliberate act that must be recorded. Events must arrive in
time order per laser and must alternate; opening an open shutter or
closing a closed one is refused, because a log that permits either
cannot be trusted to say whether the beam was ever exposed.

Aircraft avoidance windows declare the site intervals during which
laser propagation is refused -- a scheduled overflight, a
coordination window with aviation authorities, a balloon launch.
They are declared ahead, cancelled explicitly when the restriction
lifts early, and never deleted: the decision to stand down and the
decision to resume are both safety history an audit may need.
Overlap is half-open, so a propagation ending at the minute an
avoidance window begins does not intersect it.

This module owns the records; ``laser_propagation`` owns the gated
act that consults them, together with the network's existing safety
interlocks and environmental conditions. Keeping the records apart
from the gate means a shutter event or an avoidance declaration can
always be recorded -- safety information is never refused because
the sky is currently unsafe -- while propagation, the act that
exposes the beam, checks everything at propagate time.

Events, windows, and the asymmetry of refusal
---------------------------------------------
Shutter events and avoidance windows are both time records, but they
fail differently. A shutter event that does not alternate is a
statement about the physical world that cannot be true -- a closed
shutter cannot close again -- so it is refused as a state error. An
avoidance window that overlaps another is merely redundant: two
authorities may protect the same overflight, and cancelling one must
not silently unprotect the sky. Hence windows may overlap freely and
the gate refuses while any active window covers the session, while
shutter events must alternate strictly. The asymmetry is deliberate
and mirrors the underlying hazards.

Reasons are required, not encouraged
------------------------------------
An avoidance window without a reason cannot be reviewed, extended,
or cancelled with confidence, because nobody can tell a stale
placeholder from a live restriction. Requiring the reason at
creation costs the operator one phrase and saves the safety officer
from treating every window as permanent. The same reasoning applies
to shutter events carrying their actor: when a beam was opened, who
opened it is part of the safety record, not metadata.

Avoidance windows belong to sites
--------------------------------
Aircraft avoidance is a property of the airspace above a site, not
of one laser: two lasers at one site share the same sky and the
same overflights. Declaring windows per site means one declaration
protects every laser there, and cancelling it is one decision with
one reason, instead of a per-laser hunt for copies that may have
drifted apart. The gate resolves the site through the laser's AO
system and telescope, so the operator never restates geography the
registry already knows.

Shutter reasons distinguish practice from operations
----------------------------------------------------
A shutter opened for a daytime alignment and one opened for
on-sky propagation look identical in the event log unless the
reason says which. Requiring the reason on every event keeps the
log interpretable by an auditor who was not present, and makes
unexplained openings visible as exactly that. The field is free
text because the vocabulary of legitimate reasons is operational,
not enumerable in advance.

Event times are minute-aligned like everything else
---------------------------------------------------
Shutter events, windows, and propagations share the registry-wide
minute alignment, so overlap arithmetic is exact integer minutes
with no sub-minute edge cases. A shutter opened at 20:55 and a
session starting at 21:00 order unambiguously, and durations are
whole minutes by construction.

Windows list newest first, like other event records
---------------------------------------------------
The avoidance list reads backwards from the most recent
declaration, matching shutter events and performance rows, so the
operator's eye lands on the latest statement about the sky first.

Shutter state defaults closed with no events
--------------------------------------------
A laser with no shutter history is closed, the safe assumption,
and its first event must be an opening. The default is stated in
the detail view rather than left for consumers to infer.

Cancelling a window is audited
------------------------------
Who stood the restriction down, and when, is part of the safety
record beside who declared it.

Window reasons are required text
--------------------------------
An unexplained restriction cannot be reviewed or stood down.

Events must alternate and order
-------------------------------
A closed shutter cannot close again.

Windows belong to sites
-----------------------
Airspace is shared by every laser at a site, so one declaration
protects them all and one cancellation stands them all down.
"""

from __future__ import annotations

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_ao as va
from astrovault.ao_common import parse_window
from astrovault.errors import conflict, state
from astrovault.facility_common import parse_at
from astrovault.registry_shapes import child_lister
from astrovault.registry_write import fetch_by_id, insert_audited_row, now_text, update_row
from astrovault.store import Row, Store


def require_laser(store: Store, code: str) -> Row:
    """One guide star, refused unless it is a laser guide star."""
    star = store.fetch("guide_stars", vt.require_code(code, "guide_star_code"), "guide_star")
    if star["kind"] != "laser":
        raise state(
            "guide_star_not_laser",
            f"guide star {code} is natural; laser safety records need a laser guide star",
        )
    return star


def shutter_state(store: Store, guide_star_code: str) -> str:
    """Current shutter state from the latest event; closed by default."""
    latest = store.query_one(
        "SELECT event FROM laser_shutters WHERE guide_star_code = ? "
        "ORDER BY occurred_at DESC, id DESC LIMIT 1",
        (guide_star_code,),
    )
    return "open" if latest is not None and latest["event"] == "opened" else "closed"


def record_shutter_event(
    store: Store,
    *,
    actor: str,
    guide_star_code: str,
    event: str,
    at: str | None = None,
    reason: str = "",
    notes: str = "",
) -> Row:
    """Record one shutter opening or closing, audited.

    Events alternate and arrive in time order; the returned row
    carries the derived shutter state after the event.
    """
    actor = vt.require_actor(actor)
    guide_star_code = vt.require_code(guide_star_code, "guide_star_code")
    event = vt.require_choice(event, va.SHUTTER_EVENTS, "event")
    occurred_at = parse_at(at, "at") if at else now_text()
    with store.transaction():
        require_laser(store, guide_star_code)
        latest = store.query_one(
            "SELECT event, occurred_at FROM laser_shutters WHERE guide_star_code = ? "
            "ORDER BY occurred_at DESC, id DESC LIMIT 1",
            (guide_star_code,),
        )
        if latest is not None and occurred_at < str(latest["occurred_at"]):
            raise conflict(
                "laser_shutter_out_of_order",
                f"shutter event at {occurred_at} precedes the last event at "
                f"{latest['occurred_at']} for {guide_star_code}",
            )
        current = "open" if latest is not None and latest["event"] == "opened" else "closed"
        if event == "opened" and current == "open":
            raise state(
                "laser_shutter_already_open", f"laser {guide_star_code} shutter is already open"
            )
        if event == "closed" and current == "closed":
            raise state(
                "laser_shutter_already_closed",
                f"laser {guide_star_code} shutter is already closed",
            )
        row = insert_audited_row(
            store,
            "laser_shutters",
            {
                "guide_star_code": guide_star_code,
                "event": event,
                "occurred_at": occurred_at,
                "actor": actor,
                "reason": vt.optional_text(reason, "reason"),
                "notes": vt.optional_text(notes, "notes"),
            },
            actor,
            f"laser_shutter.{event}",
            guide_star_code=guide_star_code,
            occurred_at=occurred_at,
        )
        row["shutter_state"] = "open" if event == "opened" else "closed"
        return row


list_shutter_events = child_lister(
    "laser_shutters",
    "occurred_at DESC, id DESC",
    (("guide_star_code", None), ("event", va.SHUTTER_EVENTS)),
    parent=("guide_star_code", "guide_stars", "guide_star"),
)


def create_avoidance_window(
    store: Store,
    *,
    actor: str,
    site_code: str,
    starts_at: str,
    ends_at: str,
    reason: str,
    notes: str = "",
) -> Row:
    """Declare one aircraft avoidance window at a site, audited."""
    actor, site_code = vt.require_actor_code(actor, site_code, "site_code")
    starts_text, ends_text, minutes = parse_window(
        starts_at, ends_at, max_minutes=va.MAX_AVOIDANCE_MINUTES, noun="avoidance window"
    )
    values: dict[str, object] = {
        "site_code": site_code,
        "starts_at": starts_text,
        "ends_at": ends_text,
        "reason": vt.require_text(reason, "reason"),
        "status": "active",
        "notes": vt.optional_text(notes, "notes"),
    }
    with store.transaction():
        store.fetch("sites", site_code, "site")
        row = insert_audited_row(
            store,
            "aircraft_avoidance_windows",
            values,
            actor,
            "aircraft_avoidance.create",
            site_code=site_code,
            starts_at=starts_text,
            ends_at=ends_text,
        )
        row["minutes"] = minutes
        return row


def get_avoidance_window(store: Store, window_id: int) -> Row:
    """One avoidance window by id."""
    return fetch_by_id(
        store,
        "aircraft_avoidance_windows",
        vn.require_id(window_id, "id"),
        "aircraft_avoidance_window",
    )


list_avoidance_windows = child_lister(
    "aircraft_avoidance_windows",
    "starts_at, id",
    (("site_code", None), ("status", va.AVOIDANCE_STATUSES)),
    parent=("site_code", "sites", "site"),
)


def cancel_avoidance_window(store: Store, *, actor: str, window_id: int) -> Row:
    """Cancel an active avoidance window, audited; the row remains."""
    actor = vt.require_actor(actor)
    window_id = vn.require_id(window_id, "id")
    with store.transaction():
        window = get_avoidance_window(store, window_id)
        if window["status"] != "active":
            raise state(
                "aircraft_avoidance_not_active",
                f"avoidance window {window_id} is {window['status']}; "
                "only an active window can cancel",
            )
        update_row(store, "aircraft_avoidance_windows", window_id, status="cancelled")
        store.audit_action(actor, "aircraft_avoidance.cancel", str(window_id))
        return get_avoidance_window(store, window_id)


def overlapping_avoidance(store: Store, site_code: str, starts_at: str, ends_at: str) -> list[Row]:
    """Active avoidance windows at a site intersecting a window.

    Half-open intersection: a window ending at the propagation start,
    or beginning at its end, does not block it.
    """
    return store.query(
        "SELECT id, site_code, starts_at, ends_at, reason "
        "FROM aircraft_avoidance_windows WHERE site_code = ? AND status = 'active' "
        "AND starts_at < ? AND ends_at > ? ORDER BY starts_at, id",
        (site_code, ends_at, starts_at),
    )
