"""Maintenance windows: planned work that can block scheduling.

A window scopes to a site, telescope, or instrument (see
:mod:`astrovault.safety_common`). Live windows (planned or active) for one
asset may not overlap each other. A blocking window refuses new observing
runs that overlap it for the covered asset — a site window covers every
telescope at the site — while runs booked before the window existed are
reported back to the operator, never silently cancelled: creation
succeeds and the CLI exits 1 listing the affected runs. Completing or
cancelling a window frees its asset immediately.
"""

from __future__ import annotations

from dataclasses import dataclass

from astrovault import registry_common as rc
from astrovault import safety_common as sc
from astrovault import validation as v
from astrovault.declarations import (
    MAINTENANCE_KINDS,
    MAINTENANCE_LIVE_STATUSES,
    MAINTENANCE_STATUSES,
    MAINTENANCE_TRANSITIONS,
)
from astrovault.errors import ConflictError
from astrovault.store import Row, Store

MAX_WINDOW_MINUTES = 366 * 24 * 60


def _enrich(row: Row) -> Row:
    row["blocks_scheduling"] = bool(row["blocks_scheduling"])
    return row


@dataclass(frozen=True)
class WindowSpec:
    """One validated maintenance window, ready to insert in a transaction."""

    code: str
    scope_type: str
    scope_code: str
    kind: str
    starts_text: str
    ends_text: str
    description: str = ""
    assigned_to: str | None = None
    blocks_scheduling: bool = True
    status: str = "planned"

    @property
    def label(self) -> str:
        return sc.scope_label(self.scope_type, self.scope_code)


def insert_maintenance_window(store: Store, *, actor: str, spec: WindowSpec) -> Row:
    """Insert one validated window inside the caller's transaction.

    Shared by window creation and incident escalation, so overlap and
    scope rules cannot diverge between the two paths.
    """
    rc.ensure_absent(store, "maintenance_windows", spec.code, "maintenance_window")
    sc.require_scope_asset(store, spec.scope_type, spec.scope_code)
    if spec.assigned_to is not None:
        store.fetch("investigators", spec.assigned_to, "investigator")
    clash = store.query_one(
        "SELECT code, starts_at, ends_at FROM maintenance_windows "  # noqa: S608
        "WHERE scope_type = ? AND scope_code = ? "
        f"AND status IN ({', '.join('?' for _ in MAINTENANCE_LIVE_STATUSES)}) "
        "AND starts_at < ? AND ends_at > ? ORDER BY starts_at LIMIT 1",
        (
            spec.scope_type,
            spec.scope_code,
            *MAINTENANCE_LIVE_STATUSES,
            spec.ends_text,
            spec.starts_text,
        ),
    )
    if clash is not None:
        raise ConflictError(
            f"maintenance window {clash['code']} ({clash['starts_at']} to "
            f"{clash['ends_at']}) already covers {spec.label} "
            "in that period",
            code="maintenance_window_overlap",
        )
    rc.insert_row(
        store,
        "maintenance_windows",
        {
            "code": spec.code,
            "scope_type": spec.scope_type,
            "scope_code": spec.scope_code,
            "kind": spec.kind,
            "status": spec.status,
            "starts_at": spec.starts_text,
            "ends_at": spec.ends_text,
            "description": spec.description,
            "assigned_to": spec.assigned_to,
            "blocks_scheduling": 1 if spec.blocks_scheduling else 0,
        },
    )
    store.audit(
        actor,
        "maintenance.create",
        "maintenance_window",
        spec.code,
        {"scope": f"{spec.scope_type}:{spec.scope_code}", "kind": spec.kind, "status": spec.status},
    )
    return _enrich(store.fetch("maintenance_windows", spec.code, "maintenance_window"))


def create_maintenance_window(
    store: Store,
    *,
    actor: str,
    code: str,
    scope_type: str,
    scope_code: str,
    kind: str,
    starts_at: str,
    ends_at: str,
    description: str = "",
    assigned_to: str | None = None,
    blocks_scheduling: bool = True,
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    scope_type, scope_code = sc.parse_scope(scope_type, scope_code)
    kind = v.require_choice(kind, MAINTENANCE_KINDS, "kind")
    starts, ends, _minutes = v.parse_time_window(
        starts_at,
        ends_at,
        max_minutes=MAX_WINDOW_MINUTES,
        noun="maintenance window",
        too_long_code="maintenance_window_too_long",
    )
    assigned_to = v.optional_code(assigned_to, "assigned_to")
    with store.transaction():
        window = insert_maintenance_window(
            store,
            actor=actor,
            spec=WindowSpec(
                code=code,
                scope_type=scope_type,
                scope_code=scope_code,
                kind=kind,
                starts_text=v.format_datetime(starts),
                ends_text=v.format_datetime(ends),
                description=v.optional_text(description, "description"),
                assigned_to=assigned_to,
                blocks_scheduling=blocks_scheduling,
            ),
        )
        affected = (
            sc.runs_for_scope(
                store,
                scope_type,
                scope_code,
                statuses=("scheduled", "in_progress"),
                starts_at=window["starts_at"],
                ends_at=window["ends_at"],
            )
            if blocks_scheduling
            else []
        )
        window["affected_runs"] = affected
        window["affected_run_codes"] = [run["code"] for run in affected]
        return window


def get_maintenance_window(store: Store, code: str) -> Row:
    return _enrich(store.fetch("maintenance_windows", v.require_code(code), "maintenance_window"))


def list_maintenance_windows(
    store: Store,
    *,
    kind: str | None = None,
    scope_type: str | None = None,
    scope_code: str | None = None,
    assigned_to: str | None = None,
    page: rc.Page | None = None,
) -> tuple[list[Row], int]:
    scope_type, scope_code = sc.optional_scope_filters(scope_type, scope_code)
    rows, total = rc.list_entities(
        store,
        "maintenance_windows",
        statuses=MAINTENANCE_STATUSES,
        search_columns=("code", "description", "scope_code"),
        page=page,
        filters=(
            ("kind", v.optional_choice(kind, MAINTENANCE_KINDS, "kind")),
            ("scope_type", scope_type),
            ("scope_code", scope_code),
            ("assigned_to", v.optional_code(assigned_to, "assigned_to")),
        ),
    )
    return [_enrich(row) for row in rows], total


def set_maintenance_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    """Move a window through its lifecycle; completion stamps completed_at."""
    actor, code = v.require_actor_code(actor, code)
    status = v.require_choice(status, MAINTENANCE_STATUSES, "status")
    with store.transaction():
        window = store.fetch("maintenance_windows", code, "maintenance_window")
        rc.check_transition(str(window["status"]), status, MAINTENANCE_TRANSITIONS, "maintenance")
        store.conn.execute(
            "UPDATE maintenance_windows SET status = ?, "
            "completed_at = CASE WHEN ? = 'completed' THEN ? ELSE completed_at END, "
            "updated_at = ? WHERE code = ?",
            (status, status, rc.now_text(), rc.now_text(), code),
        )
        store.audit(
            actor,
            "maintenance.status",
            "maintenance_window",
            code,
            {"from": window["status"], "to": status},
        )
        return get_maintenance_window(store, code)


def blocking_window_for_run(
    store: Store, assets: sc.RunAssets, *, starts_text: str, ends_text: str
) -> Row | None:
    """The live blocking window covering a run, if any (site scope included)."""
    params = assets.scope_params()
    params.update({"starts_at": starts_text, "ends_at": ends_text})
    live = ", ".join(f":live_{index}" for index in range(len(MAINTENANCE_LIVE_STATUSES)))
    params.update(
        {f"live_{index}": status for index, status in enumerate(MAINTENANCE_LIVE_STATUSES)}
    )
    return store.query_one(
        "SELECT code, scope_type, scope_code, kind, starts_at, ends_at "  # noqa: S608
        f"FROM maintenance_windows WHERE blocks_scheduling = 1 AND status IN ({live}) "
        f"AND {sc.scope_match_sql()} AND starts_at < :ends_at AND ends_at > :starts_at "
        "ORDER BY starts_at LIMIT 1",
        params,
    )


def ensure_no_blocking_window(
    store: Store, assets: sc.RunAssets, *, starts_text: str, ends_text: str
) -> None:
    """Refuse run creation/start inside a blocking maintenance window."""
    window = blocking_window_for_run(store, assets, starts_text=starts_text, ends_text=ends_text)
    if window is not None:
        raise ConflictError(
            f"maintenance window {window['code']} ({window['kind']}, "
            f"{sc.scope_label(str(window['scope_type']), str(window['scope_code']))}, "
            f"{window['starts_at']} to {window['ends_at']}) blocks scheduling then",
            code="maintenance_blocks_scheduling",
        )
