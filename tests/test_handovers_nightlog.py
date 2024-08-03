"""Handovers (critical block, linked incidents) and night-log immutability."""

import sqlite3

import pytest

from astrovault import handover_items, handovers, incidents, nightlog, shifts, staff
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.safety_common import AssetScope
from astrovault.store import Store
from tests.conftest import ACTOR, call_with, make_shift, make_site, make_staff, raises_code

HANDOVER = {
    "actor": ACTOR,
    "code": "ho-1",
    "site_code": "cerro-alto",
    "outgoing_staff_code": "op-1",
    "incoming_staff_code": "op-2",
    "summary": "Dome shutter stiff; flats done.",
}


def hand_over(store: Store, **overrides: object) -> dict:
    return call_with(store, handovers.create_handover, HANDOVER, overrides)


def add_item(store: Store, **overrides: object) -> dict:
    defaults = {"actor": ACTOR, "handover_code": "ho-1", "text": "Check shutter motor"}
    return call_with(store, handover_items.add_handover_item, defaults, overrides)


@pytest.fixture()
def roster(store: Store) -> Store:
    make_site(store)
    make_staff(store)
    make_staff(store, "op-2", email="op-2@example.org", staff_role="engineer")
    return store


def test_create_with_shift_links(roster: Store) -> None:
    make_shift(roster)
    make_shift(
        roster,
        "shift-2",
        staff_code="op-2",
        starts_at="2027-03-02T12:00:00Z",
        ends_at="2027-03-02T20:00:00Z",
    )
    handover = hand_over(roster, outgoing_shift_code="shift-1", incoming_shift_code="shift-2")
    assert handover["status"] == "open" and handover["created_at"]
    assert handover["item_count"] == 0 and handover["open_incident_count"] == 0
    rows, total = handovers.list_handovers(roster, site_code="cerro-alto")
    assert total == 1 and rows[0]["code"] == "ho-1"
    assert handovers.get_handover(roster, "ho-1")["summary"].startswith("Dome shutter")


def test_create_refusals(roster: Store) -> None:
    with raises_code(ValidationError, "handover_same_staff", 2):
        hand_over(roster, incoming_staff_code="op-1")
    with raises_code(ValidationError, "blank_field", 2):
        hand_over(roster, summary=" ")
    with raises_code(NotFoundError, "site_not_found", 1):
        hand_over(roster, site_code="nowhere")
    with raises_code(NotFoundError, "staff_member_not_found", 1):
        hand_over(roster, incoming_staff_code="ghost-1")
    make_shift(roster, staff_code="op-2")
    with raises_code(ConflictError, "handover_shift_mismatch", 1):
        hand_over(roster, outgoing_shift_code="shift-1")  # belongs to op-2
    shifts.set_shift_status(roster, actor=ACTOR, code="shift-1", status="cancelled")
    staff.set_staff_status(roster, actor=ACTOR, code="op-2", status="on-leave")
    with raises_code(ConflictError, "staff_not_active", 1):
        hand_over(roster)


def test_critical_item_blocks_close_until_acknowledged(roster: Store) -> None:
    hand_over(roster)
    minor = add_item(roster)
    critical = add_item(roster, text="Laser interlock fault", severity="critical")
    assert minor["status"] == "open" and critical["severity"] == "critical"
    with raises_code(ConflictError, "handover_critical_unacknowledged", 1) as caught:
        handovers.close_handover(roster, actor=ACTOR, code="ho-1")
    assert str(critical["id"]) in str(caught.value)
    # Critical cannot be resolved unseen, nor acknowledged by the wrong person.
    with raises_code(StateError, "handover_critical_unacknowledged", 1):
        handover_items.resolve_handover_item(roster, actor=ACTOR, item_id=critical["id"])
    with raises_code(ConflictError, "handover_acknowledger_mismatch", 1):
        handover_items.acknowledge_handover_item(
            roster, actor=ACTOR, item_id=critical["id"], acknowledged_by="op-1"
        )
    acked = handover_items.acknowledge_handover_item(
        roster, actor="op-2", item_id=critical["id"], acknowledged_by="op-2"
    )
    assert acked["status"] == "acknowledged" and acked["acknowledged_at"]
    with raises_code(StateError, "handover_item_not_open", 1):
        handover_items.acknowledge_handover_item(
            roster, actor="op-2", item_id=critical["id"], acknowledged_by="op-2"
        )
    # Acknowledged critical may remain unresolved at close.
    closed = handovers.close_handover(roster, actor=ACTOR, code="ho-1")
    assert closed["status"] == "closed" and closed["closed_at"]
    assert closed["open_item_count"] == 2
    assert closed["unacknowledged_critical_count"] == 0
    with raises_code(StateError, "handover_not_open", 1):
        add_item(roster, text="too late")
    with raises_code(StateError, "handover_not_open", 1):
        handovers.close_handover(roster, actor=ACTOR, code="ho-1")


def test_item_resolution_and_linked_incident_counts(roster: Store) -> None:
    hand_over(roster)
    incidents.create_incident(
        roster,
        actor=ACTOR,
        code="inc-1",
        scope=AssetScope("site", "cerro-alto"),
        severity="major",
        title="Shutter motor fault",
    )
    item = add_item(roster, severity="major", incident_code="inc-1")
    add_item(roster, text="Same fault, second note", incident_code="inc-1")
    with raises_code(NotFoundError, "incident_not_found", 1):
        add_item(roster, incident_code="ghost-1")
    handover = handovers.get_handover(roster, "ho-1")
    assert handover["item_count"] == 2 and handover["open_item_count"] == 2
    assert handover["open_incident_count"] == 1  # distinct incident
    resolved = handover_items.resolve_handover_item(roster, actor=ACTOR, item_id=item["id"])
    assert resolved["status"] == "resolved" and resolved["resolved_at"]
    with raises_code(StateError, "already_in_state", 1):
        handover_items.resolve_handover_item(roster, actor=ACTOR, item_id=item["id"])
    incidents.set_incident_status(
        roster, actor=ACTOR, code="inc-1", status="resolved", resolution="Motor replaced"
    )
    handover = handovers.get_handover(roster, "ho-1")
    assert handover["open_incident_count"] == 0 and handover["open_item_count"] == 1
    rows, total = handover_items.list_handover_items(roster, "ho-1")
    assert total == 2 and rows[0]["id"] == item["id"]
    with raises_code(NotFoundError, "handover_not_found", 1):
        handover_items.list_handover_items(roster, "ghost-1")
    with raises_code(NotFoundError, "handover_item_not_found", 1):
        handover_items.resolve_handover_item(roster, actor=ACTOR, item_id=999)


ENTRY = {
    "actor": ACTOR,
    "site_code": "cerro-alto",
    "author_staff_code": "op-1",
    "category": "observation",
    "text": "Opened at 20:05, seeing 1.1 arcsec.",
    "log_date": "2027-03-01",
}


def log_entry(store: Store, **overrides: object) -> dict:
    return call_with(store, nightlog.add_entry, ENTRY, overrides)


def test_night_log_entries_and_corrections(roster: Store) -> None:
    first = log_entry(roster)
    assert first["is_correction"] is False and first["corrected_by_entry_ids"] == []
    correction = log_entry(
        roster,
        category="weather",
        text="Correction: seeing was 1.4 arcsec.",
        corrects_entry_id=first["id"],
    )
    assert correction["is_correction"] is True
    assert nightlog.get_entry(roster, first["id"])["corrected_by_entry_ids"] == [correction["id"]]
    rows, total = nightlog.list_entries(roster, site_code="cerro-alto", log_date="2027-03-01")
    assert total == 2 and [row["id"] for row in rows] == [first["id"], correction["id"]]
    rows, total = nightlog.list_entries(roster, category="weather")
    assert total == 1 and rows[0]["id"] == correction["id"]
    with raises_code(NotFoundError, "night_log_entry_not_found", 1):
        nightlog.get_entry(roster, 999)
    with raises_code(ValidationError, "invalid_choice", 2):
        log_entry(roster, category="gossip")
    with raises_code(NotFoundError, "night_log_entry_not_found", 1):
        log_entry(roster, corrects_entry_id=999)


def test_night_log_author_and_correction_site(roster: Store) -> None:
    make_site(roster, "other-site", name="Other")
    entry = log_entry(roster)
    with raises_code(ConflictError, "night_log_correction_site_mismatch", 1):
        log_entry(roster, site_code="other-site", corrects_entry_id=entry["id"])
    staff.set_staff_status(roster, actor=ACTOR, code="op-1", status="on-leave")
    with raises_code(ConflictError, "staff_not_active", 1):
        log_entry(roster)


def test_night_log_is_immutable(roster: Store) -> None:
    entry = log_entry(roster)
    # No mutation surface in the domain module...
    assert not hasattr(nightlog, "update_entry")
    assert not hasattr(nightlog, "delete_entry")
    # ...and the database itself refuses, even bypassing the domain.
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        roster.conn.execute(
            "UPDATE night_log_entries SET text = 'rewritten' WHERE id = ?", (entry["id"],)
        )
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        roster.conn.execute("DELETE FROM night_log_entries WHERE id = ?", (entry["id"],))
    assert nightlog.get_entry(roster, entry["id"])["text"].startswith("Opened at")


def test_get_missing_handover(roster: Store) -> None:
    with raises_code(NotFoundError, "handover_not_found", 1):
        handovers.get_handover(roster, "ghost-1")
