"""Incidents: reported faults, tracked to resolution, escalatable.

An incident scopes to a site, telescope, or instrument and may link the
maintenance window and observing run it relates to (both must actually
cover the incident's asset). Reporting never changes asset status by
itself — a critical incident flags that operator action is required and
suggests escalation, but only an operator escalates. Escalation is one
transaction: engage a manual-hold interlock, open an emergency blocking
maintenance window, link it to the incident, and move the incident to
investigating — all of it commits or none of it does. An incident may
be assigned to an active staff member at report time or later with
``assign_incident``; assignment is ownership, not a status change.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import staff as staff_domain
from astrovault import validation as v
from astrovault.declarations import (
    ASSET_SCOPES,
    INCIDENT_SEVERITIES,
    INCIDENT_STATUSES,
    INCIDENT_TRANSITIONS,
)
from astrovault.errors import ConflictError, StateError, ValidationError
from astrovault.interlocks import InterlockSpec, insert_interlock
from astrovault.maintenance import MAX_WINDOW_MINUTES, WindowSpec, insert_maintenance_window
from astrovault.notification_events import notify_incident_critical
from astrovault.registry_shapes import getter, insert_audited, lister
from astrovault.safety_common import AssetScope, require_scope_asset, run_matches_scope
from astrovault.store import Row, Store


def _enrich(row: Row) -> Row:
    critical = row["severity"] == "critical" and row["status"] in ("open", "investigating")
    row["operator_action_required"] = critical
    row["suggested_action"] = (
        "escalate: engage a manual-hold interlock and open emergency maintenance"
        if critical
        else ""
    )
    return row


def _check_links(
    store: Store, scope: AssetScope, window_code: str | None, run_code: str | None
) -> None:
    if window_code is not None:
        window = store.fetch("maintenance_windows", window_code, "maintenance_window")
        if (window["scope_type"], window["scope_code"]) != (scope.scope_type, scope.scope_code):
            raise ConflictError(
                f"maintenance window {window_code} covers "
                f"{window['scope_type']} {window['scope_code']}, not {scope.label}",
                code="incident_link_scope_mismatch",
            )
    if run_code is not None:
        run = store.fetch("observing_runs", run_code, "run")
        telescope = store.fetch("telescopes", str(run["telescope_code"]), "telescope")
        if not run_matches_scope(run, str(telescope["site_code"]), scope):
            raise ConflictError(
                f"run {run_code} does not cover {scope.label}", code="incident_link_scope_mismatch"
            )


def create_incident(
    store: Store,
    *,
    actor: str,
    code: str,
    scope: AssetScope,
    severity: str,
    title: str,
    description: str = "",
    occurred_at: str | None = None,
    maintenance_window_code: str | None = None,
    run_code: str | None = None,
    assigned_staff_code: str | None = None,
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    occurred = (
        v.require_minute_aligned(v.parse_datetime(occurred_at, "occurred_at"), "occurred_at")
        if occurred_at
        else v.utc_now().replace(second=0, microsecond=0)
    )
    values: dict[str, object] = {
        "code": code,
        "scope_type": scope.scope_type,
        "scope_code": scope.scope_code,
        "severity": v.require_choice(severity, INCIDENT_SEVERITIES, "severity"),
        "status": "open",
        "title": v.require_text(title, "title"),
        "description": v.optional_text(description, "description"),
        "reported_by": actor,
        "occurred_at": v.format_datetime(occurred),
        "maintenance_window_code": v.optional_code(
            maintenance_window_code, "maintenance_window_code"
        ),
        "run_code": v.optional_code(run_code, "run_code"),
        "assigned_staff_code": v.optional_code(assigned_staff_code, "assigned_staff_code"),
    }
    with store.transaction():
        rc.ensure_absent(store, "incidents", code, "incident")
        require_scope_asset(store, scope)
        if values["assigned_staff_code"] is not None:
            staff_domain.require_active_staff(store, str(values["assigned_staff_code"]))
        _check_links(
            store,
            scope,
            values["maintenance_window_code"],  # type: ignore[arg-type]
            values["run_code"],  # type: ignore[arg-type]
        )
        incident = insert_audited(
            store,
            "incidents",
            "incident",
            values,
            actor=actor,
            detail={
                "scope": scope.key,
                "severity": values["severity"],
                "assigned_staff": values["assigned_staff_code"],
            },
            enrich=_enrich,
        )
        if values["severity"] == "critical":
            sent = notify_incident_critical(
                store,
                incident,
                event="created",
                detail="A critical incident was reported.",
            )
            incident["notification_ids"] = [row["id"] for row in sent]
        return incident


get_incident = getter("incidents", "incident", _enrich)


list_incidents = lister(
    "incidents",
    INCIDENT_STATUSES,
    ("code", "title", "description", "scope_code"),
    filters=(
        ("severity", INCIDENT_SEVERITIES),
        ("scope_type", ASSET_SCOPES),
        ("scope_code", None),
        ("assigned_staff_code", None),
    ),
    enrich=_enrich,
)


def assign_incident(
    store: Store, *, actor: str, code: str, staff_code: str | None = None, clear: bool = False
) -> Row:
    """Assign an open incident to active staff, or clear the assignment."""
    actor, code = v.require_actor_code(actor, code)
    if clear and staff_code is not None:
        raise ValidationError("give a staff code or --clear, not both", code="ambiguous_assignment")
    if not clear and staff_code is None:
        raise ValidationError(
            "give a staff code to assign, or --clear to unassign", code="assignment_required"
        )
    staff_code = v.optional_code(staff_code, "staff_code")
    with store.transaction():
        incident = store.fetch("incidents", code, "incident")
        if incident["status"] not in ("open", "investigating"):
            raise StateError(
                f"incident {code} is {incident['status']}; only open incidents take assignment",
                code="incident_not_assignable",
            )
        if staff_code is not None:
            staff_domain.require_active_staff(store, staff_code)
        rc.update_row(store, "incidents", code, {"assigned_staff_code": staff_code})
        store.audit(
            actor,
            "incident.assign",
            "incident",
            code,
            {"from": incident["assigned_staff_code"], "to": staff_code},
        )
        return get_incident(store, code)


def set_incident_status(
    store: Store, *, actor: str, code: str, status: str, resolution: str = ""
) -> Row:
    """Move an incident through its lifecycle; resolving needs a resolution."""
    actor, code = v.require_actor_code(actor, code)
    status = v.require_choice(status, INCIDENT_STATUSES, "status")
    resolution = v.optional_text(resolution, "resolution")
    if status == "resolved" and not resolution:
        raise ValidationError(
            "resolving an incident requires a resolution", code="resolution_required"
        )
    with store.transaction():
        incident = store.fetch("incidents", code, "incident")
        rc.check_transition(str(incident["status"]), status, INCIDENT_TRANSITIONS, "incident")
        values: dict[str, object] = {"status": status}
        if status == "resolved":
            values.update(resolution=resolution, resolved_at=rc.now_text())
        elif status == "investigating" and incident["status"] == "resolved":
            values.update(resolution="", resolved_at=None)
        rc.update_row(store, "incidents", code, values)
        store.audit(
            actor, "incident.status", "incident", code, {"from": incident["status"], "to": status}
        )
        return get_incident(store, code)


def escalate_incident(
    store: Store,
    *,
    actor: str,
    code: str,
    interlock_code: str,
    window_code: str,
    window_starts_at: str,
    window_ends_at: str,
    reason: str = "",
) -> dict[str, object]:
    """Engage a manual hold and open emergency maintenance, atomically."""
    actor, code = v.require_actor_code(actor, code)
    interlock_code = v.require_code(interlock_code, "interlock_code")
    window_code = v.require_code(window_code, "window_code")
    starts, ends, _minutes = v.parse_time_window(
        window_starts_at,
        window_ends_at,
        max_minutes=MAX_WINDOW_MINUTES,
        noun="maintenance window",
        too_long_code="maintenance_window_too_long",
    )
    reason = v.optional_text(reason, "reason")
    with store.transaction():
        incident = store.fetch("incidents", code, "incident")
        if incident["status"] in ("resolved", "closed"):
            raise StateError(
                f"incident {code} is {incident['status']} and cannot be escalated",
                code="incident_not_escalatable",
            )
        scope = AssetScope(str(incident["scope_type"]), str(incident["scope_code"]))
        hold_reason = reason or f"Escalated from incident {code}: {incident['title']}"
        interlock = insert_interlock(
            store,
            actor=actor,
            spec=InterlockSpec(
                code=interlock_code, scope=scope, interlock_type="manual-hold", reason=hold_reason
            ),
        )
        window = insert_maintenance_window(
            store,
            actor=actor,
            spec=WindowSpec(
                code=window_code,
                scope=scope,
                kind="emergency",
                starts_text=v.format_datetime(starts),
                ends_text=v.format_datetime(ends),
                description=hold_reason,
                blocks_scheduling=True,
                status="active",
            ),
        )
        rc.update_row(
            store,
            "incidents",
            code,
            {"status": "investigating", "maintenance_window_code": window_code},
        )
        notification_ids: list[object] = []
        if incident["severity"] == "critical":
            sent = notify_incident_critical(
                store,
                incident,
                event="escalated",
                detail="The incident was escalated: a manual-hold interlock "
                "is engaged and emergency maintenance is open.",
            )
            notification_ids = [row["id"] for row in sent]
        store.audit(
            actor,
            "incident.escalate",
            "incident",
            code,
            {
                "interlock": interlock_code,
                "maintenance_window": window_code,
                "notification_ids": notification_ids,
            },
        )
        return {
            "incident": get_incident(store, code),
            "interlock": interlock,
            "maintenance_window": window,
            "notification_ids": notification_ids,
        }
