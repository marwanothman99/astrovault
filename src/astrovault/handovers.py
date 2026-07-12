"""Shift handovers: outgoing to incoming, with tracked open items.

A handover names the outgoing and incoming staff (different, both
active), optionally the shifts each side worked — validated to belong
to that person at that site — and a required summary. Items carry a
severity and may link an incident; the handover reports its open item
count and how many distinct linked incidents are still open, derived
set-based on every read.

The incoming member acknowledges items. A critical item must be
acknowledged before it can be resolved, and a handover cannot close
while any critical item is unacknowledged — the night does not change
hands over an unseen critical fault. Acknowledged-but-unresolved items
may close with the handover; they remain visible on the record.
"""

from __future__ import annotations

from astrovault import staff as staff_domain
from astrovault import validation_text as vt
from astrovault.errors import conflict, missing, refuse, state
from astrovault.registry_list import equals_clauses
from astrovault.registry_shapes import inserter, like_extra, query_lister
from astrovault.registry_write import coded_values, now_text, update_row
from astrovault.store import Row, Store
from astrovault.vocab_coordination import HANDOVER_STATUSES

_COUNTS_SQL = (
    "(SELECT COUNT(*) FROM handover_items i WHERE i.handover_code = h.code) AS item_count, "
    "(SELECT COUNT(*) FROM handover_items i WHERE i.handover_code = h.code "
    "AND i.status != 'resolved') AS open_item_count, "
    "(SELECT COUNT(*) FROM handover_items i WHERE i.handover_code = h.code "
    "AND i.severity = 'critical' AND i.status = 'open') "
    "AS unacknowledged_critical_count, "
    "(SELECT COUNT(DISTINCT i.incident_code) FROM handover_items i "
    "JOIN incidents inc ON inc.code = i.incident_code "
    "WHERE i.handover_code = h.code AND inc.status IN ('open', 'investigating')) "
    "AS open_incident_count"
)


def _fetch(store: Store, code: str) -> Row:
    row = store.query_one(
        """
        SELECT h.*,
          (SELECT COUNT(*) FROM handover_items i
           WHERE i.handover_code = h.code) AS item_count,
          (SELECT COUNT(*) FROM handover_items i
           WHERE i.handover_code = h.code
           AND i.status != 'resolved') AS open_item_count,
          (SELECT COUNT(*) FROM handover_items i
           WHERE i.handover_code = h.code
           AND i.severity = 'critical' AND i.status = 'open')
           AS unacknowledged_critical_count,
          (SELECT COUNT(DISTINCT i.incident_code) FROM handover_items i
           JOIN incidents inc ON inc.code = i.incident_code
           WHERE i.handover_code = h.code
           AND inc.status IN ('open', 'investigating')) AS open_incident_count
        FROM handovers h WHERE h.code = ?
        """,
        (code,),
    )
    if row is None:
        raise missing("handover_not_found", f"handover not found: {code}")
    return row


def _check_shift_link(
    store: Store, shift_code: str | None, *, staff_code: str, site_code: str, side: str
) -> None:
    if shift_code is None:
        return
    shift = store.fetch("shifts", shift_code, "shift")
    if shift["staff_code"] != staff_code or shift["site_code"] != site_code:
        raise conflict(
            "handover_shift_mismatch",
            f"{side} shift {shift_code} belongs to {shift['staff_code']} at "
            f"{shift['site_code']}, not {staff_code} at {site_code}",
        )


_insert = inserter("handovers", "handover")


def create_handover(
    store: Store,
    *,
    actor: str,
    code: str,
    site_code: str,
    outgoing_staff_code: str,
    incoming_staff_code: str,
    summary: str,
    outgoing_shift_code: str | None = None,
    incoming_shift_code: str | None = None,
) -> Row:
    actor, code = vt.require_actor_code(actor, code)
    site_code, outgoing_staff_code, incoming_staff_code = vt.require_codes(
        site_code=site_code,
        outgoing_staff_code=outgoing_staff_code,
        incoming_staff_code=incoming_staff_code,
    )
    if outgoing_staff_code == incoming_staff_code:
        raise refuse("handover_same_staff", "outgoing and incoming staff must differ")
    values = coded_values(
        code,
        status="open",
        site_code=site_code,
        outgoing_staff_code=outgoing_staff_code,
        incoming_staff_code=incoming_staff_code,
        outgoing_shift_code=vt.optional_code(outgoing_shift_code, "outgoing_shift_code"),
        incoming_shift_code=vt.optional_code(incoming_shift_code, "incoming_shift_code"),
        summary=vt.require_text(summary, "summary", max_length=2000),
    )
    with store.transaction():
        store.fetch("sites", site_code, "site")
        staff_domain.require_active_staff(store, outgoing_staff_code)
        staff_domain.require_active_staff(store, incoming_staff_code)
        _check_shift_link(
            store,
            values["outgoing_shift_code"],  # type: ignore[arg-type]
            staff_code=outgoing_staff_code,
            site_code=site_code,
            side="outgoing",
        )
        _check_shift_link(
            store,
            values["incoming_shift_code"],  # type: ignore[arg-type]
            staff_code=incoming_staff_code,
            site_code=site_code,
            side="incoming",
        )
        _insert(
            store,
            values,
            actor,
            site=site_code,
            outgoing=outgoing_staff_code,
            incoming=incoming_staff_code,
        )
        return _fetch(store, code)


def get_handover(store: Store, code: str) -> Row:
    return _fetch(store, vt.require_code(code))


list_handovers = query_lister(
    f"h.*, {_COUNTS_SQL}",
    "FROM handovers h",
    "h.created_at, h.code",
    {
        "status": ("h.status", HANDOVER_STATUSES),
        "site_code": ("h.site_code", None),
        "outgoing_staff_code": ("h.outgoing_staff_code", None),
        "incoming_staff_code": ("h.incoming_staff_code", None),
    },
    extra=like_extra("h.code", "h.summary"),
)


def open_handover(store: Store, code: str) -> Row:
    handover = store.fetch("handovers", code, "handover")
    if handover["status"] != "open":
        raise state(
            "handover_not_open", f"handover {code} is {handover['status']}; its items are frozen"
        )
    return handover


def close_handover(store: Store, *, actor: str, code: str) -> Row:
    actor, code = vt.require_actor_code(actor, code)
    with store.transaction():
        open_handover(store, code)
        blockers = store.query(
            "SELECT id FROM handover_items WHERE handover_code = ? "
            "AND severity = 'critical' AND status = 'open' ORDER BY id",
            (code,),
        )
        if blockers:
            ids = ", ".join(str(row["id"]) for row in blockers)
            raise conflict(
                "handover_critical_unacknowledged",
                f"handover {code} cannot close with {len(blockers)} unacknowledged "
                f"critical item(s): {ids}",
            )
        update_row(store, "handovers", code, status="closed", closed_by=actor, closed_at=now_text())
        store.audit_action(actor, "handover.close", code)
        return _fetch(store, code)


def open_handover_digest(store: Store, *, site_code: str | None = None) -> dict[str, object]:
    """Open handovers per site, with the critical items still unseen.

    One row per site that has open handovers; sites with none are absent
    rather than zero-filled, so the digest is exactly the list of places
    needing attention. ``oldest_open_at`` exposes a handover nobody has
    closed since a previous night.
    """
    site = vt.optional_code(site_code, "site_code")
    if site is not None:
        store.fetch("sites", site, "site")
    fragment, params = equals_clauses({"h.site_code": site})
    rows = store.query(
        "SELECT h.site_code, COUNT(DISTINCT h.code) AS open_handovers, "
        "COUNT(i.id) AS open_items, "
        "SUM(CASE WHEN i.severity = 'critical' AND i.status = 'open' "
        "THEN 1 ELSE 0 END) AS unacknowledged_critical, "
        "MIN(h.created_at) AS oldest_open_at "
        "FROM handovers h LEFT JOIN handover_items i "
        "ON i.handover_code = h.code AND i.status != 'resolved' "
        "WHERE h.status = 'open' AND " + fragment + " GROUP BY h.site_code ORDER BY h.site_code",
        params,
    )
    for row in rows:
        row["unacknowledged_critical"] = int(row["unacknowledged_critical"] or 0)
    critical = sum(int(row["unacknowledged_critical"]) for row in rows)
    return {
        "site_code": site,
        "rows": rows,
        "open_handovers": sum(int(row["open_handovers"]) for row in rows),
        "unacknowledged_critical": critical,
    }
