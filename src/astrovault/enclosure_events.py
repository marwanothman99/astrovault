"""Enclosure events: the append-only log shutter state derives from.

Opening is gated (operational, no active fault, no engaged interlock
covering site/telescope, conditions not unsafe at the event instant);
closing is never gated by interlocks, conditions, fault, or status.
Rotating requires an open shutter and reports a shortest-arc slew
estimate in ceiling seconds. A fault blocks opening and rotating until
cleared with a reason. Events must be recorded in time order per
enclosure so the derived state in :mod:`astrovault.enclosures` is
unambiguous. See that module for the full contract.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation_text as vt
from astrovault import vocab_facilities as vf
from astrovault.enclosures import get_enclosure
from astrovault.errors import conflict, refuse, state
from astrovault.facility_common import parse_at
from astrovault.registry_shapes import child_lister
from astrovault.site_thresholds import evaluate_conditions
from astrovault.store import Row, Store
from astrovault.validation_numbers import optional_int


def _engaged_interlocks(store: Store, enclosure: Row) -> list[Row]:
    """Engaged interlocks covering the enclosure's site or telescope."""
    return store.query(
        "SELECT code, scope_type, scope_code, interlock_type, reason "
        "FROM safety_interlocks WHERE status = 'engaged' AND "
        "((scope_type = 'site' AND scope_code = ?) "
        "OR (scope_type = 'telescope' AND scope_code = ?)) "
        "ORDER BY engaged_at, code",
        (enclosure["site_code"], enclosure["telescope_code"]),
    )


def _check_open(store: Store, enclosure: Row, at: str) -> str:
    """Gate an open event; return the conditions status for the reply."""
    if enclosure["status"] != "operational":
        raise state(
            "enclosure_not_operational",
            f"enclosure {enclosure['code']} is {enclosure['status']}; "
            "only an operational enclosure may open",
        )
    if enclosure["fault_active"]:
        raise state(
            "enclosure_fault_active",
            f"enclosure {enclosure['code']} has an active fault; "
            "clear it with a reason before opening",
        )
    if enclosure["shutter_state"] == "open":
        raise state("enclosure_already_open", f"enclosure {enclosure['code']} is already open")
    engaged = _engaged_interlocks(store, enclosure)
    if engaged:
        first = engaged[0]
        raise conflict(
            "safety_interlock_engaged",
            f"safety interlock {first['code']} ({first['interlock_type']}, "
            f"{first['scope_type']} {first['scope_code']}) is engaged: "
            f"{first['reason']}" + (f" (+{len(engaged) - 1} more)" if len(engaged) > 1 else ""),
        )
    evaluation = evaluate_conditions(store, str(enclosure["site_code"]), at=at)
    if evaluation["status"] == "unsafe":
        raise conflict(
            "conditions_unsafe",
            f"conditions at {enclosure['site_code']} are unsafe at {at}; "
            "the enclosure stays shut",
        )
    return str(evaluation["status"])


def _check_event(enclosure: Row, event: str) -> None:
    """Transition rules for every event except the gated open."""
    code = enclosure["code"]
    if event == "close" and enclosure["shutter_state"] == "closed":
        raise state("enclosure_already_closed", f"enclosure {code} is already closed")
    if event == "rotate":
        if enclosure["shutter_state"] != "open":
            raise state(
                "enclosure_not_open",
                f"enclosure {code} is {enclosure['shutter_state']}; rotate requires open",
            )
        if enclosure["fault_active"]:
            raise state(
                "enclosure_fault_active",
                f"enclosure {code} has an active fault; it must not rotate",
            )
        if enclosure["status"] in ("fault", "decommissioned"):
            raise state(
                "enclosure_not_operational",
                f"enclosure {code} is {enclosure['status']}; it must not rotate",
            )
    if event == "fault":
        if enclosure["status"] == "decommissioned":
            raise state(
                "enclosure_decommissioned",
                f"enclosure {code} is decommissioned; fault events are refused",
            )
        if enclosure["fault_active"]:
            raise state(
                "enclosure_fault_active",
                f"enclosure {code} already has an active fault",
            )
    if event == "cleared" and not enclosure["fault_active"]:
        raise state("enclosure_no_active_fault", f"enclosure {code} has no active fault to clear")


def _slew_estimate(enclosure: Row, azimuth: int) -> tuple[int | None, int | None]:
    """Shortest-arc slew distance and ceiling seconds for a rotate."""
    previous = enclosure["current_azimuth_milli_deg"]
    if previous is None:
        return None, None
    delta = abs(azimuth - int(previous)) % 360_000
    delta = min(delta, 360_000 - delta)
    rate = int(enclosure["slew_rate_milli_deg_per_sec"])
    return delta, -(-delta // rate)


def record_enclosure_event(
    store: Store,
    *,
    actor: str,
    code: str,
    event: str,
    at: str | None = None,
    azimuth_milli_deg: int | None = None,
    reason: str = "",
) -> Row:
    """Record one enclosure event under the transition/safety rules."""
    actor, code = vt.require_actor_code(actor, code)
    event = vt.require_choice(event, vf.ENCLOSURE_EVENTS, "event")
    occurred_at = parse_at(at, "at") if at else rc.now_text()
    azimuth = optional_int(
        azimuth_milli_deg, "azimuth_milli_deg", minimum=0, maximum=vf.AZIMUTH_MAX_MILLI_DEG
    )
    if event == "rotate" and azimuth is None:
        raise refuse("azimuth_required", "rotate requires --azimuth-milli-deg")
    reason = (
        vt.require_text(reason, "reason")
        if event in ("fault", "cleared")
        else vt.optional_text(reason, "reason")
    )
    with store.transaction():
        enclosure = get_enclosure(store, code)
        if event in ("open", "close", "rotate") and enclosure["kind"] == "open-air":
            raise state(
                "enclosure_no_shutter",
                f"enclosure {code} is open-air; it has no shutter to {event}",
            )
        last_at = enclosure["last_event_at"]
        if last_at is not None and occurred_at < str(last_at):
            raise conflict(
                "enclosure_event_out_of_order",
                f"event at {occurred_at} precedes the last event at {last_at} "
                f"for enclosure {code}",
            )
        conditions_status = _check_open(store, enclosure, occurred_at) if event == "open" else None
        if event != "open":
            _check_event(enclosure, event)
        slew_milli_deg, slew_seconds = (
            _slew_estimate(enclosure, azimuth)
            if event == "rotate" and azimuth is not None
            else (None, None)
        )
        event_id = rc.insert_row(
            store,
            "enclosure_events",
            {
                "enclosure_code": code,
                "event": event,
                "occurred_at": occurred_at,
                "azimuth_milli_deg": azimuth,
                "actor": actor,
                "reason": reason,
            },
        )
        store.audit_action(
            actor, f"enclosure.{event}", code, occurred_at=occurred_at, azimuth_milli_deg=azimuth
        )
        row = store.query_one("SELECT * FROM enclosure_events WHERE id = ?", (event_id,))
        assert row is not None  # noqa: S101 - just inserted in this transaction
        fresh = get_enclosure(store, code)
        row["shutter_state"] = fresh["shutter_state"]
        row["fault_active"] = fresh["fault_active"]
        row["conditions_status"] = conditions_status
        row["slew_milli_deg"] = slew_milli_deg
        row["estimated_slew_seconds"] = slew_seconds
        return row


list_enclosure_events = child_lister(
    "enclosure_events",
    "occurred_at DESC, id DESC",
    (("enclosure_code", None), ("event", vf.ENCLOSURE_EVENTS)),
    parent=("enclosure_code", "enclosures", "enclosure"),
)
