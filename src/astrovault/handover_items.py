"""Handover items: the tracked open issues a handover carries.

Items are added while the handover is open, acknowledged by the incoming
staff member, and resolved once dealt with. A critical item must be
acknowledged before resolution, and ``handovers.close_handover`` refuses
to close over an unacknowledged critical item.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault.declarations_coordination import HANDOVER_SEVERITIES
from astrovault.errors import conflict, state
from astrovault.handovers import open_handover
from astrovault.store import Row, Store
from astrovault.validation_numbers import require_id
from astrovault.validation_text import (
    optional_code,
    require_actor,
    require_actor_code,
    require_choice,
    require_text,
)


def add_handover_item(
    store: Store,
    *,
    actor: str,
    handover_code: str,
    text: str,
    severity: str = "minor",
    incident_code: str | None = None,
) -> Row:
    actor, handover_code = require_actor_code(actor, handover_code, "handover_code")
    values: dict[str, object] = {
        "handover_code": handover_code,
        "text": require_text(text, "text", max_length=2000),
        "severity": require_choice(severity, HANDOVER_SEVERITIES, "severity"),
        "status": "open",
        "incident_code": optional_code(incident_code, "incident_code"),
    }
    with store.transaction():
        open_handover(store, handover_code)
        if values["incident_code"] is not None:
            store.fetch("incidents", str(values["incident_code"]), "incident")
        item_id = rc.insert_row(store, "handover_items", values)
        store.audit(
            actor,
            "handover_item.create",
            "handover",
            handover_code,
            item=item_id,
            severity=values["severity"],
            incident=values["incident_code"],
        )
        return rc.fetch_by_id(store, "handover_items", item_id, "handover_item")


def list_handover_items(
    store: Store, handover_code: str, *, limit: int = 100, offset: int = 0
) -> tuple[list[Row], int]:
    return rc.list_child_rows(store, "handover_items", handover_code, page=(limit, offset))


def _item_and_handover(store: Store, item_id: int) -> tuple[Row, Row]:
    item_id = require_id(item_id, "item_id")
    item = rc.fetch_by_id(store, "handover_items", item_id, "handover_item")
    return item, open_handover(store, str(item["handover_code"]))


def acknowledge_handover_item(
    store: Store, *, actor: str, item_id: int, acknowledged_by: str
) -> Row:
    """The incoming member acknowledges one open item."""
    actor, acknowledged_by = require_actor_code(actor, acknowledged_by, "acknowledged_by")
    with store.transaction():
        item, handover = _item_and_handover(store, item_id)
        if acknowledged_by != handover["incoming_staff_code"]:
            raise conflict(
                "handover_acknowledger_mismatch",
                f"handover {handover['code']} items are acknowledged by incoming "
                f"staff {handover['incoming_staff_code']}, not {acknowledged_by}",
            )
        if item["status"] != "open":
            raise state(
                "handover_item_not_open",
                f"handover item {item_id} is {item['status']}; only open items "
                "can be acknowledged",
            )
        rc.update_row(
            store,
            "handover_items",
            item_id,
            status="acknowledged",
            acknowledged_by=acknowledged_by,
            acknowledged_at=rc.now_text(),
        )
        store.audit(
            actor,
            "handover_item.acknowledge",
            "handover",
            str(handover["code"]),
            item=item_id,
            by=acknowledged_by,
        )
        return rc.fetch_by_id(store, "handover_items", item_id, "handover_item")


def resolve_handover_item(store: Store, *, actor: str, item_id: int) -> Row:
    actor = require_actor(actor)
    with store.transaction():
        item, handover = _item_and_handover(store, item_id)
        if item["status"] == "resolved":
            raise state("already_in_state", f"handover item {item_id} is already resolved")
        if item["severity"] == "critical" and item["status"] == "open":
            raise state(
                "handover_critical_unacknowledged",
                f"critical handover item {item_id} must be acknowledged by "
                f"{handover['incoming_staff_code']} before it can be resolved",
            )
        rc.update_row(
            store,
            "handover_items",
            item_id,
            status="resolved",
            resolved_by=actor,
            resolved_at=rc.now_text(),
        )
        store.audit(actor, "handover_item.resolve", "handover", str(handover["code"]), item=item_id)
        return rc.fetch_by_id(store, "handover_items", item_id, "handover_item")
