"""Laser propagation sessions: segregated approval, gated completion.

The gate itself lives in ``laser_gate``.

A propagation session is one declared interval of laser exposure.
It is requested by one actor, approved by a different actor -- the
safety-officer segregation the network applies to interlock release
and follow-up approval, repeated in the schema as a CHECK -- and
completed by the propagate act, which re-checks every safety
condition at that moment rather than trusting the state when the
session was planned or approved. Planning ahead is allowed under
any conditions, exactly as run creation is; exposure is the gated
act. Cancellation withdraws a planned or approved session; a
completed session is history and cannot cancel.

The gate refuses propagation while any of these stand: the laser or
its AO system is not operational; the shutter is closed; an active
aircraft avoidance window at the site intersects the session window
(half-open); a safety interlock covering the site, telescope, or
instrument is engaged; or environmental conditions at the site are
unsafe at the session start. Unknown conditions -- no fresh reading
-- warn in the payload but do not block, matching run starts and
enclosure opening: a dead weather station must not silently ground
the network, and the evaluation status rides in every check payload
so the warning is visible rather than implied. The check report
states every blocker at once, so an operator fixes the whole list
instead of discovering blockers one refusal at a time; the
propagate act refuses with the first blocker's code and names the
rest.

Completed minutes accumulate per laser in the propagation log --
the exposure total a safety review asks for -- derived from
completed sessions, never stored, so a cancelled or merely approved
session contributes nothing.
"""

from __future__ import annotations

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_ao as va
from astrovault.ao_common import parse_window
from astrovault.errors import conflict, denied, state
from astrovault.laser_gate import propagation_blockers
from astrovault.laser_safety import require_laser
from astrovault.registry_shapes import child_lister
from astrovault.registry_write import fetch_by_id, insert_audited_row, now_text, update_row
from astrovault.store import Row, Store


def create_propagation(
    store: Store,
    *,
    actor: str,
    guide_star_code: str,
    starts_at: str,
    ends_at: str,
    notes: str = "",
) -> Row:
    """Request one propagation session, audited; planning is ungated."""
    actor = vt.require_actor(actor)
    guide_star_code = vt.require_code(guide_star_code, "guide_star_code")
    starts_text, ends_text, minutes = parse_window(
        starts_at, ends_at, max_minutes=va.MAX_PROPAGATION_MINUTES, noun="propagation"
    )
    with store.transaction():
        require_laser(store, guide_star_code)
        clash = store.query_one(
            "SELECT id FROM laser_propagations WHERE guide_star_code = ? "
            "AND status <> 'cancelled' AND starts_at < ? AND ends_at > ? "
            "ORDER BY starts_at, id LIMIT 1",
            (guide_star_code, ends_text, starts_text),
        )
        if clash is not None:
            raise conflict(
                "laser_propagation_overlap",
                f"laser {guide_star_code} already has propagation {clash['id']} "
                "overlapping this window",
            )
        return insert_audited_row(
            store,
            "laser_propagations",
            {
                "guide_star_code": guide_star_code,
                "starts_at": starts_text,
                "ends_at": ends_text,
                "minutes": minutes,
                "status": "planned",
                "requested_by": actor,
                "notes": vt.optional_text(notes, "notes"),
            },
            actor,
            "laser_propagation.create",
            guide_star_code=guide_star_code,
            starts_at=starts_text,
            ends_at=ends_text,
        )


def get_propagation(store: Store, propagation_id: int) -> Row:
    """One propagation session by id."""
    return fetch_by_id(
        store, "laser_propagations", vn.require_id(propagation_id, "id"), "laser_propagation"
    )


list_propagations = child_lister(
    "laser_propagations",
    "starts_at, id",
    (("guide_star_code", None), ("status", va.PROPAGATION_STATUSES)),
    parent=("guide_star_code", "guide_stars", "guide_star"),
)


def approve_propagation(store: Store, *, actor: str, propagation_id: int) -> Row:
    """Approve a planned session; the requester may not approve it."""
    actor = vt.require_actor(actor)
    propagation_id = vn.require_id(propagation_id, "id")
    with store.transaction():
        session = get_propagation(store, propagation_id)
        if session["status"] != "planned":
            raise state(
                "laser_propagation_not_planned",
                f"propagation {propagation_id} is {session['status']}; "
                "only a planned session can be approved",
            )
        if actor == session["requested_by"]:
            raise denied(
                "laser_approval_segregation",
                f"{actor} requested propagation {propagation_id}; "
                "a different actor must approve it",
            )
        update_row(
            store,
            "laser_propagations",
            propagation_id,
            status="approved",
            approved_by=actor,
            approved_at=now_text(),
        )
        store.audit_action(
            actor,
            "laser_propagation.approve",
            str(propagation_id),
            requested_by=session["requested_by"],
        )
        return get_propagation(store, propagation_id)


def propagate(store: Store, *, actor: str, propagation_id: int) -> Row:
    """Complete an approved session if every safety gate passes."""
    actor = vt.require_actor(actor)
    propagation_id = vn.require_id(propagation_id, "id")
    with store.transaction():
        session = get_propagation(store, propagation_id)
        if session["status"] != "approved":
            raise state(
                "laser_propagation_not_approved",
                f"propagation {propagation_id} is {session['status']}; "
                "only an approved session can propagate",
            )
        report = propagation_blockers(
            store,
            str(session["guide_star_code"]),
            str(session["starts_at"]),
            str(session["ends_at"]),
        )
        blockers = report["blockers"]
        assert isinstance(blockers, list)  # noqa: S101 - built above
        if blockers:
            first = blockers[0]
            raise conflict(
                str(first["code"]),
                f"propagation {propagation_id} refused: {first['message']}"
                + (f" (+{len(blockers) - 1} more blockers)" if len(blockers) > 1 else ""),
            )
        update_row(
            store,
            "laser_propagations",
            propagation_id,
            status="completed",
            propagated_by=actor,
            propagated_at=now_text(),
        )
        store.audit_action(
            actor,
            "laser_propagation.propagate",
            str(propagation_id),
            guide_star_code=session["guide_star_code"],
            minutes=session["minutes"],
            conditions_status=report["conditions_status"],
        )
        row = get_propagation(store, propagation_id)
        totals = store.query_one(
            "SELECT COALESCE(SUM(minutes), 0) AS minutes FROM laser_propagations "
            "WHERE guide_star_code = ? AND status = 'completed'",
            (session["guide_star_code"],),
        )
        assert totals is not None  # noqa: S101 - aggregate always returns one row
        row["propagation_minutes_total"] = int(totals["minutes"])
        row["conditions_status"] = report["conditions_status"]
        return row


def cancel_propagation(store: Store, *, actor: str, propagation_id: int) -> Row:
    """Cancel a planned or approved session, audited."""
    actor = vt.require_actor(actor)
    propagation_id = vn.require_id(propagation_id, "id")
    with store.transaction():
        session = get_propagation(store, propagation_id)
        if session["status"] not in ("planned", "approved"):
            raise state(
                "laser_propagation_not_cancellable",
                f"propagation {propagation_id} is {session['status']}; "
                "only a planned or approved session can cancel",
            )
        update_row(store, "laser_propagations", propagation_id, status="cancelled")
        store.audit_action(actor, "laser_propagation.cancel", str(propagation_id))
        return get_propagation(store, propagation_id)


def propagation_log(
    store: Store,
    *,
    guide_star_code: str | None = None,
    ao_system_code: str | None = None,
    site_code: str | None = None,
) -> dict[str, object]:
    """Completed propagation minutes per laser, with stated filters."""
    guide_star_code = vt.optional_code(guide_star_code, "guide_star_code")
    ao_system_code = vt.optional_code(ao_system_code, "ao_system_code")
    site_code = vt.optional_code(site_code, "site_code")
    if guide_star_code is not None:
        require_laser(store, guide_star_code)
    if ao_system_code is not None:
        store.fetch("ao_systems", ao_system_code, "ao_system")
    if site_code is not None:
        store.fetch("sites", site_code, "site")
    rows = store.query(
        "SELECT g.code AS guide_star_code, g.ao_system_code, t.site_code, "
        "COUNT(p.id) AS completed_sessions, COALESCE(SUM(p.minutes), 0) AS minutes "
        "FROM guide_stars g "
        "JOIN ao_systems a ON a.code = g.ao_system_code "
        "JOIN telescopes t ON t.code = a.telescope_code "
        "LEFT JOIN laser_propagations p ON p.guide_star_code = g.code "
        "AND p.status = 'completed' "
        "WHERE g.kind = 'laser' "
        "AND (? IS NULL OR g.code = ?) AND (? IS NULL OR g.ao_system_code = ?) "
        "AND (? IS NULL OR t.site_code = ?) "
        "GROUP BY g.code, g.ao_system_code, t.site_code ORDER BY g.code",
        (
            guide_star_code,
            guide_star_code,
            ao_system_code,
            ao_system_code,
            site_code,
            site_code,
        ),
    )
    return {
        "lasers": rows,
        "total_sessions": sum(int(row["completed_sessions"]) for row in rows),
        "total_minutes": sum(int(row["minutes"]) for row in rows),
    }
