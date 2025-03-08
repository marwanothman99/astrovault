"""Telemetry alerts: deduped warn/crit lifecycle per channel.

A threshold breach opens an alert, or updates the unresolved alert for
the same channel and severity (``breach_count`` and ``last_seen_at``)
instead of opening a duplicate — the partial unique index in migration
12 is the backstop. Acknowledgement records who is on it; resolution
requires a stated resolution and frees the channel/severity pair so a
later breach opens a fresh alert. A critical alert never engages a
safety interlock by itself: an operator does that explicitly with
:func:`engage_interlock_for_alert`, which engages the interlock on the
channel's asset scope in the same transaction and links it here.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault.declarations_engineering import (
    ALERT_SEVERITIES,
    ALERT_STATUSES,
)
from astrovault.declarations_operations import INTERLOCK_TYPES
from astrovault.errors import state
from astrovault.interlocks import InterlockSpec, insert_interlock
from astrovault.registry_shapes import read_shapes
from astrovault.safety_common import AssetScope
from astrovault.store import Row, Store
from astrovault.validation_numbers import format_milli
from astrovault.validation_text import (
    optional_text,
    require_actor_code,
    require_choice,
    require_code,
    require_text,
)


def enrich_alert(row: Row) -> Row:
    """Attach the exact last breaching value as decimal text."""
    row["last_value"] = format_milli(int(row["last_value_milli"]))
    return row


def record_breach(
    store: Store,
    *,
    actor: str,
    channel: Row,
    severity: str,
    recorded_at: str,
    value_milli: int,
    reading_id: int,
) -> tuple[Row, bool]:
    """Open or update the unresolved alert for a breach, in the caller's txn.

    Returns ``(alert, created)``. Out-of-order readings are honoured:
    ``opened_at`` is the earliest breach and ``last_seen_at`` /
    ``last_value_milli`` describe the latest one, whichever arrived
    first in the database.
    """
    existing = store.query_one(
        "SELECT * FROM alerts WHERE channel_code = ? AND severity = ? "
        "AND status IN ('open', 'acknowledged')",
        (channel["code"], severity),
    )
    if existing is None:
        code = f"alert-{reading_id}-{severity}"
        rc.insert_row(
            store,
            "alerts",
            {
                "code": code,
                "channel_code": channel["code"],
                "severity": severity,
                "status": "open",
                "opened_at": recorded_at,
                "last_seen_at": recorded_at,
                "breach_count": 1,
                "last_value_milli": value_milli,
            },
        )
        store.audit_action(
            actor,
            "alert.open",
            code,
            channel=channel["code"],
            severity=severity,
            value_milli=value_milli,
            recorded_at=recorded_at,
        )
        return enrich_alert(store.fetch("alerts", code, "alert")), True
    values: dict[str, object] = {"breach_count": int(existing["breach_count"]) + 1}
    if recorded_at < str(existing["opened_at"]):
        values["opened_at"] = recorded_at
    if recorded_at >= str(existing["last_seen_at"]):
        values["last_seen_at"] = recorded_at
        values["last_value_milli"] = value_milli
    rc.update_row(store, "alerts", existing["code"], values)
    store.audit_action(
        actor,
        "alert.rebreach",
        existing["code"],
        channel=channel["code"],
        severity=severity,
        breach_count=values["breach_count"],
        recorded_at=recorded_at,
    )
    return enrich_alert(store.fetch("alerts", str(existing["code"]), "alert")), False


get_alert, list_alerts = read_shapes(
    "alerts",
    "alert",
    ALERT_STATUSES,
    ("code", "resolution"),
    filters=(("channel_code", None), ("severity", ALERT_SEVERITIES)),
    enrich=enrich_alert,
)


def _unresolved(store: Store, code: str, action: str) -> Row:
    alert = store.fetch("alerts", code, "alert")
    if alert["status"] == "resolved":
        raise state("alert_resolved", f"alert {code} is resolved; it cannot be {action}")
    return alert


def acknowledge_alert(store: Store, *, actor: str, code: str) -> Row:
    """Acknowledge an open alert, recording who took it."""
    actor, code = require_actor_code(actor, code)
    with store.transaction():
        alert = _unresolved(store, code, "acknowledged")
        if alert["status"] == "acknowledged":
            raise state(
                "alert_already_acknowledged",
                f"alert {code} is already acknowledged by {alert['acknowledged_by']}",
            )
        stamp = rc.now_text()
        rc.update_row(
            store,
            "alerts",
            code,
            status="acknowledged",
            acknowledged_by=actor,
            acknowledged_at=stamp,
        )
        store.audit_action(actor, "alert.acknowledge", code, channel=alert["channel_code"])
        return enrich_alert(store.fetch("alerts", code, "alert"))


def resolve_alert(store: Store, *, actor: str, code: str, resolution: str) -> Row:
    """Resolve an open/acknowledged alert with a stated resolution."""
    actor, code = require_actor_code(actor, code)
    resolution = require_text(resolution, "resolution")
    with store.transaction():
        alert = _unresolved(store, code, "resolved")
        rc.update_row(
            store,
            "alerts",
            code,
            status="resolved",
            resolved_at=rc.now_text(),
            resolution=resolution,
        )
        store.audit_action(
            actor,
            "alert.resolve",
            code,
            channel=alert["channel_code"],
            severity=alert["severity"],
            breach_count=alert["breach_count"],
        )
        return enrich_alert(store.fetch("alerts", code, "alert"))


def engage_interlock_for_alert(
    store: Store,
    *,
    actor: str,
    code: str,
    interlock_code: str,
    interlock_type: str = "manual-hold",
    reason: str = "",
) -> Row:
    """Explicitly engage an interlock for a critical unresolved alert.

    The interlock scopes to the alert channel's asset. Warn alerts and
    resolved alerts refuse: stopping an asset is a critical-only,
    deliberate act, never a side effect of ingest.
    """
    actor, code = require_actor_code(actor, code)
    interlock_code = require_code(interlock_code, "interlock_code")
    with store.transaction():
        alert = _unresolved(store, code, "used to engage an interlock")
        if alert["severity"] != "crit":
            raise state(
                "alert_not_critical",
                f"alert {code} is {alert['severity']}; only crit alerts engage interlocks",
            )
        channel = store.fetch("telemetry_channels", str(alert["channel_code"]), "telemetry_channel")
        scope = AssetScope(str(channel["scope_type"]), str(channel["scope_code"]))
        spec = InterlockSpec(
            code=interlock_code,
            scope=scope,
            interlock_type=require_choice(interlock_type, INTERLOCK_TYPES, "interlock_type"),
            reason=optional_text(reason, "reason")
            or f"critical telemetry alert {code} on channel {alert['channel_code']}",
        )
        interlock = insert_interlock(store, actor=actor, spec=spec)
        rc.update_row(store, "alerts", code, interlock_code=interlock_code)
        store.audit_action(
            actor, "alert.engage_interlock", code, interlock=interlock_code, scope=scope.key
        )
        result = enrich_alert(store.fetch("alerts", code, "alert"))
        result["interlock"] = interlock
        return result
