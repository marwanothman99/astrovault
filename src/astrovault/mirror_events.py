"""Mirror events: install, remove, coat, inspect (clean via cleanings).

The event log is append-only and recorded in time order per mirror.
Transitions: ``install`` seats a stored mirror (one installed mirror
per telescope and role — a conflict naming the holder, backed by a
partial unique index), ``remove`` returns it to storage, ``coat``
sends a stored mirror to coating and, recorded again while
``in-coating``, completes the recoating with the new coating type and
measured fresh reflectivity (the coating date is the event date), and
``inspect`` records an optional measured reflectivity against the
model prediction for that date without changing state. An installed
mirror must be removed before it can be coated or retired; a retired
mirror takes no further events. A ``clean`` event is written by
``cleanings.record_cleaning`` together with the measured before/after
row, never on its own, so the log cannot claim a cleaning nobody
measured.

Equal instants are allowed (a removal and a coating dispatch can
share a minute), but an event earlier than the mirror's last event
is refused, because the log is the authority for status and a
backdated transition would make the derivation ambiguous. The
install conflict names the mirror already holding the telescope
and role, so the operator knows what to remove first. Completing
a coating before the previous coating date is refused for the
same reason: the degradation clock cannot run backwards. An
inspection measurement above the fresh cap is refused, while one
below prediction is recorded with its variance, which is how a
coating ageing faster than its declared rate first shows up.
"""

from __future__ import annotations

from astrovault import validation_text as vt
from astrovault.errors import conflict, refuse, state
from astrovault.facility_common import parse_at
from astrovault.mirror_model import predicted_reflectivity_bps, require_reflectivity_within_cap
from astrovault.registry_shapes import child_lister
from astrovault.registry_write import insert_row, now_text, update_row
from astrovault.store import Row, Store
from astrovault.telescopes import require_live_telescope
from astrovault.validation_dates import parse_date
from astrovault.validation_numbers import optional_int
from astrovault.vocab_optics import MIRROR_COATINGS, MIRROR_EVENTS


def check_event_order(store: Store, mirror_code: str, occurred_at: str) -> None:
    """Events are recorded in time order per mirror (equal is allowed)."""
    last = store.query_one(
        "SELECT MAX(occurred_at) AS last_at FROM mirror_events WHERE mirror_code = ?",
        (mirror_code,),
    )
    if last is not None and last["last_at"] is not None and occurred_at < str(last["last_at"]):
        raise conflict(
            "mirror_event_out_of_order",
            f"event at {occurred_at} precedes the last event at {last['last_at']} "
            f"for mirror {mirror_code}",
        )


def insert_mirror_event(
    store: Store,
    *,
    mirror_code: str,
    event: str,
    occurred_at: str,
    actor: str,
    notes: str = "",
    coating: str | None = None,
    reflectivity_bps: int | None = None,
) -> int:
    """Append one event row; callers own the transaction and audit."""
    return insert_row(
        store,
        "mirror_events",
        {
            "mirror_code": mirror_code,
            "event": event,
            "occurred_at": occurred_at,
            "actor": actor,
            "coating": coating,
            "reflectivity_bps": reflectivity_bps,
            "notes": notes,
        },
    )


def _check_install(store: Store, mirror: Row) -> None:
    if mirror["status"] == "installed":
        raise state(
            "mirror_already_installed",
            f"mirror {mirror['code']} is already installed on {mirror['telescope_code']}",
        )
    if mirror["status"] != "stored":
        raise state(
            "mirror_not_stored",
            f"mirror {mirror['code']} is {mirror['status']}; only a stored "
            "mirror can be installed",
        )
    require_live_telescope(store, str(mirror["telescope_code"]))
    holder = store.query_one(
        "SELECT code FROM mirrors WHERE telescope_code = ? AND role = ? "
        "AND status = 'installed' AND code != ?",
        (mirror["telescope_code"], mirror["role"], mirror["code"]),
    )
    if holder is not None:
        raise conflict(
            "mirror_role_occupied",
            f"telescope {mirror['telescope_code']} already has installed "
            f"{mirror['role']} mirror {holder['code']}; remove it first",
        )


def _coat_outcome(
    mirror: Row, occurred_at: str, coating: str | None, reflectivity_bps: int | None
) -> tuple[str, dict[str, object]]:
    """Status and mirror updates for a coat event in either direction."""
    code = mirror["code"]
    if mirror["status"] == "installed":
        raise state(
            "mirror_installed",
            f"mirror {code} is installed; remove it before coating",
        )
    if mirror["status"] == "stored":
        if coating is not None or reflectivity_bps is not None:
            raise refuse(
                "coat_result_early",
                "sending a mirror to coating takes no --coating/--reflectivity-bps; "
                "record those when the coating completes",
            )
        return "in-coating", {}
    # Completing: the new coating and its measured fresh reflectivity.
    if coating is None or reflectivity_bps is None:
        raise refuse(
            "coat_result_required",
            "completing a coating requires --coating and --reflectivity-bps",
        )
    require_reflectivity_within_cap(coating, reflectivity_bps, "reflectivity_bps")
    coated_on = occurred_at[:10]
    if coated_on < str(mirror["coated_on"]):
        raise conflict(
            "mirror_event_out_of_order",
            f"coating completed {coated_on} precedes the previous coating "
            f"date {mirror['coated_on']} for mirror {code}",
        )
    return "stored", {
        "coating": coating,
        "coated_on": coated_on,
        "reflectivity_bps": reflectivity_bps,
    }


def record_mirror_event(
    store: Store,
    *,
    actor: str,
    code: str,
    at: str | None = None,
    event: str = "inspect",
    coating: str | None = None,
    reflectivity_bps: int | None = None,
    notes: str = "",
) -> Row:
    """Record one install/remove/coat/inspect event under the rules."""
    actor, code = vt.require_actor_code(actor, code)
    event = vt.require_choice(event, MIRROR_EVENTS, "event")
    if event == "clean":
        raise refuse(
            "cleaning_details_required",
            "a cleaning is recorded with its method and measured "
            "reflectivity (mirror clean / cleaning record), not as a bare event",
        )
    occurred_at = parse_at(at, "at") if at else now_text()
    coating = vt.optional_choice(coating, MIRROR_COATINGS, "coating")
    reflectivity = optional_int(reflectivity_bps, "reflectivity_bps", minimum=1, maximum=10_000)
    notes = vt.optional_text(notes, "notes")
    with store.transaction():
        mirror = store.fetch("mirrors", code, "mirror")
        if mirror["status"] == "retired":
            raise state("mirror_retired", f"mirror {code} is retired; events are refused")
        check_event_order(store, code, occurred_at)
        updates: dict[str, object] = {}
        if event == "install":
            _check_install(store, mirror)
            updates = {"status": "installed"}
        elif event == "remove":
            if mirror["status"] != "installed":
                raise state(
                    "mirror_not_installed",
                    f"mirror {code} is {mirror['status']}; only an installed "
                    "mirror can be removed",
                )
            updates = {"status": "stored"}
        elif event == "coat":
            status, fields = _coat_outcome(mirror, occurred_at, coating, reflectivity)
            updates = {"status": status, **fields}
        else:  # inspect
            if coating is not None:
                raise refuse(
                    "inspect_coating_not_allowed",
                    "an inspection records a measurement, not a coating change",
                )
            if reflectivity is not None:
                require_reflectivity_within_cap(
                    str(mirror["coating"]), reflectivity, "reflectivity_bps"
                )
        if event in ("install", "remove") and (coating is not None or reflectivity is not None):
            raise refuse(
                "event_fields_not_allowed",
                f"a {event} event takes no --coating/--reflectivity-bps",
            )
        event_id = insert_mirror_event(
            store,
            mirror_code=code,
            event=event,
            occurred_at=occurred_at,
            actor=actor,
            notes=notes,
            coating=coating if event == "coat" else None,
            reflectivity_bps=reflectivity,
        )
        if updates:
            update_row(store, "mirrors", code, updates)
        store.audit_action(
            actor,
            f"mirror.{event}",
            code,
            occurred_at=occurred_at,
            status=updates.get("status", mirror["status"]),
            coating=coating,
            reflectivity_bps=reflectivity,
        )
        row = store.query_one("SELECT * FROM mirror_events WHERE id = ?", (event_id,))
        assert row is not None  # noqa: S101 - just inserted in this transaction
        fresh = store.fetch("mirrors", code, "mirror")
        row["mirror_status"] = fresh["status"]
        if event == "inspect":
            coated_on = parse_date(str(fresh["coated_on"]), "coated_on")
            predicted = predicted_reflectivity_bps(
                int(fresh["reflectivity_bps"]),
                str(fresh["coating"]),
                coated_on,
                max(parse_date(occurred_at[:10], "at"), coated_on),
            )
            row["predicted_reflectivity_bps"] = predicted
            row["variance_bps"] = reflectivity - predicted if reflectivity is not None else None
        return row


list_mirror_events = child_lister(
    "mirror_events",
    "occurred_at DESC, id DESC",
    (("mirror_code", None), ("event", MIRROR_EVENTS)),
    parent=("mirror_code", "mirrors", "mirror"),
)
