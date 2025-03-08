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
from astrovault.declarations_operations import (
    ASSET_SCOPES,
    INCIDENT_SEVERITIES,
    INCIDENT_STATUSES,
    INCIDENT_TRANSITIONS,
)
from astrovault.errors import conflict, refuse, state
from astrovault.interlocks import InterlockSpec, insert_interlock
from astrovault.maintenance import MAX_WINDOW_MINUTES, WindowSpec, insert_maintenance_window
from astrovault.notification_events import notification_ids, notify_incident_critical
from astrovault.registry_shapes import inserter, read_shapes
from astrovault.safety_common import AssetScope, require_scope_asset, run_matches_scope
from astrovault.store import Row, Store
from astrovault.validation_dates import (
    format_datetime,
    parse_datetime,
    parse_time_window,
    require_minute_aligned,
    utc_now,
)
from astrovault.validation_text import (
    optional_code,
    optional_text,
    require_actor_code,
    require_choice,
    require_codes,
    require_text,
)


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
            raise conflict(
                "incident_link_scope_mismatch",
                f"maintenance window {window_code} covers "
                f"{window['scope_type']} {window['scope_code']}, not {scope.label}",
            )
    if run_code is not None:
        run = store.fetch("observing_runs", run_code, "run")
        telescope = store.fetch("telescopes", str(run["telescope_code"]), "telescope")
        if not run_matches_scope(run, str(telescope["site_code"]), scope):
            raise conflict(
                "incident_link_scope_mismatch", f"run {run_code} does not cover {scope.label}"
            )


_insert = inserter("incidents", "incident", enrich=_enrich)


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
    actor, code = require_actor_code(actor, code)
    occurred = (
        require_minute_aligned(parse_datetime(occurred_at, "occurred_at"), "occurred_at")
        if occurred_at
        else utc_now().replace(second=0, microsecond=0)
    )
    values = rc.coded_values(
        code,
        status="open",
        scope_type=scope.scope_type,
        scope_code=scope.scope_code,
        severity=require_choice(severity, INCIDENT_SEVERITIES, "severity"),
        title=require_text(title, "title"),
        description=optional_text(description, "description"),
        reported_by=actor,
        occurred_at=format_datetime(occurred),
        maintenance_window_code=optional_code(maintenance_window_code, "maintenance_window_code"),
        run_code=optional_code(run_code, "run_code"),
        assigned_staff_code=optional_code(assigned_staff_code, "assigned_staff_code"),
    )
    with store.transaction():
        require_scope_asset(store, scope)
        if values["assigned_staff_code"] is not None:
            staff_domain.require_active_staff(store, str(values["assigned_staff_code"]))
        _check_links(
            store,
            scope,
            values["maintenance_window_code"],  # type: ignore[arg-type]
            values["run_code"],  # type: ignore[arg-type]
        )
        incident = _insert(
            store,
            values,
            actor,
            scope=scope.key,
            severity=values["severity"],
            assigned_staff=values["assigned_staff_code"],
        )
        if values["severity"] == "critical":
            sent = notify_incident_critical(
                store, incident, event="created", detail="A critical incident was reported."
            )
            incident["notification_ids"] = notification_ids(sent)
        return incident


get_incident, list_incidents = read_shapes(
    "incidents",
    "incident",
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
    actor, code = require_actor_code(actor, code)
    if clear and staff_code is not None:
        raise refuse("ambiguous_assignment", "give a staff code or --clear, not both")
    if not clear and staff_code is None:
        raise refuse("assignment_required", "give a staff code to assign, or --clear to unassign")
    staff_code = optional_code(staff_code, "staff_code")
    with store.transaction():
        incident = store.fetch("incidents", code, "incident")
        if incident["status"] not in ("open", "investigating"):
            raise state(
                "incident_not_assignable",
                f"incident {code} is {incident['status']}; only open incidents take assignment",
            )
        if staff_code is not None:
            staff_domain.require_active_staff(store, staff_code)
        rc.update_row(store, "incidents", code, assigned_staff_code=staff_code)
        store.audit_action(
            actor,
            "incident.assign",
            code,
            **{"from": incident["assigned_staff_code"]},
            to=staff_code,
        )
        return get_incident(store, code)


def set_incident_status(
    store: Store, *, actor: str, code: str, status: str, resolution: str = ""
) -> Row:
    """Move an incident through its lifecycle; resolving needs a resolution."""
    actor, code = require_actor_code(actor, code)
    status = require_choice(status, INCIDENT_STATUSES, "status")
    resolution = optional_text(resolution, "resolution")
    if status == "resolved" and not resolution:
        raise refuse("resolution_required", "resolving an incident requires a resolution")
    with store.transaction():
        incident = store.fetch("incidents", code, "incident")
        rc.check_transition(str(incident["status"]), status, INCIDENT_TRANSITIONS, "incident")
        values: dict[str, object] = {"status": status}
        if status == "resolved":
            values.update(resolution=resolution, resolved_at=rc.now_text())
        elif status == "investigating" and incident["status"] == "resolved":
            values.update(resolution="", resolved_at=None)
        rc.update_row(store, "incidents", code, values)
        store.audit_action(
            actor, "incident.status", code, **{"from": incident["status"]}, to=status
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
    actor, code = require_actor_code(actor, code)
    interlock_code, window_code = require_codes(
        interlock_code=interlock_code,
        window_code=window_code,
    )
    starts, ends, _minutes = parse_time_window(
        window_starts_at,
        window_ends_at,
        max_minutes=MAX_WINDOW_MINUTES,
        noun="maintenance window",
        too_long_code="maintenance_window_too_long",
    )
    reason = optional_text(reason, "reason")
    with store.transaction():
        incident = store.fetch("incidents", code, "incident")
        if incident["status"] in ("resolved", "closed"):
            raise state(
                "incident_not_escalatable",
                f"incident {code} is {incident['status']} and cannot be escalated",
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
                starts_text=format_datetime(starts),
                ends_text=format_datetime(ends),
                description=hold_reason,
                blocks_scheduling=True,
                status="active",
            ),
        )
        rc.update_row(
            store, "incidents", code, status="investigating", maintenance_window_code=window_code
        )
        sent_ids: list[object] = []
        if incident["severity"] == "critical":
            sent = notify_incident_critical(
                store,
                incident,
                event="escalated",
                detail="The incident was escalated: a manual-hold interlock "
                "is engaged and emergency maintenance is open.",
            )
            sent_ids = notification_ids(sent)
        store.audit_action(
            actor,
            "incident.escalate",
            code,
            interlock=interlock_code,
            maintenance_window=window_code,
            notification_ids=sent_ids,
        )
        return {
            "incident": get_incident(store, code),
            "interlock": interlock,
            "maintenance_window": window,
            "notification_ids": sent_ids,
        }
