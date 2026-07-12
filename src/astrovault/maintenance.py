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

from astrovault import safety_common as sc
from astrovault import vocab_operations as vo
from astrovault.errors import conflict
from astrovault.notification_events import notification_ids, notify_maintenance_scheduled
from astrovault.registry_shapes import read_shapes
from astrovault.registry_status import check_transition
from astrovault.registry_write import ensure_absent, insert_row, now_text
from astrovault.store import Row, Store
from astrovault.validation_dates import format_datetime, parse_time_window
from astrovault.validation_text import optional_code, optional_text, require_actor_code, require_choice

MAX_WINDOW_MINUTES = 366 * 24 * 60


def _enrich(row: Row) -> Row:
    row["blocks_scheduling"] = bool(row["blocks_scheduling"])
    return row


@dataclass(frozen=True)
class WindowSpec:
    """One validated maintenance window, ready to insert in a transaction."""

    code: str
    scope: sc.AssetScope
    kind: str
    starts_text: str
    ends_text: str
    description: str = ""
    assigned_to: str | None = None
    blocks_scheduling: bool = True
    status: str = "planned"


def insert_maintenance_window(store: Store, *, actor: str, spec: WindowSpec) -> Row:
    """Insert one validated window inside the caller's transaction.

    Shared by window creation and incident escalation, so overlap and
    scope rules cannot diverge between the two paths.
    """
    ensure_absent(store, "maintenance_windows", spec.code, "maintenance_window")
    sc.require_scope_asset(store, spec.scope)
    if spec.assigned_to is not None:
        store.fetch("investigators", spec.assigned_to, "investigator")
    clash = store.query_one(
        "SELECT code, starts_at, ends_at FROM maintenance_windows "
        "WHERE scope_type = ? AND scope_code = ? "
        "AND status IN (?, ?) "
        "AND starts_at < ? AND ends_at > ? ORDER BY starts_at LIMIT 1",
        (
            spec.scope.scope_type,
            spec.scope.scope_code,
            *vo.MAINTENANCE_LIVE_STATUSES,
            spec.ends_text,
            spec.starts_text,
        ),
    )
    if clash is not None:
        raise conflict(
            "maintenance_window_overlap",
            f"maintenance window {clash['code']} ({clash['starts_at']} to "
            f"{clash['ends_at']}) already covers {spec.scope.label} "
            "in that period",
        )
    insert_row(
        store,
        "maintenance_windows",
        {
            "code": spec.code,
            "scope_type": spec.scope.scope_type,
            "scope_code": spec.scope.scope_code,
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
        scope=spec.scope.key,
        kind=spec.kind,
        status=spec.status,
    )
    return _enrich(store.fetch("maintenance_windows", spec.code, "maintenance_window"))


def create_maintenance_window(
    store: Store,
    *,
    actor: str,
    code: str,
    scope: sc.AssetScope,
    kind: str,
    starts_at: str,
    ends_at: str,
    description: str = "",
    assigned_to: str | None = None,
    blocks_scheduling: bool = True,
) -> Row:
    actor, code = require_actor_code(actor, code)
    kind = require_choice(kind, vo.MAINTENANCE_KINDS, "kind")
    starts, ends, _minutes = parse_time_window(
        starts_at,
        ends_at,
        max_minutes=MAX_WINDOW_MINUTES,
        noun="maintenance window",
        too_long_code="maintenance_window_too_long",
    )
    assigned_to = optional_code(assigned_to, "assigned_to")
    with store.transaction():
        window = insert_maintenance_window(
            store,
            actor=actor,
            spec=WindowSpec(
                code=code,
                scope=scope,
                kind=kind,
                starts_text=format_datetime(starts),
                ends_text=format_datetime(ends),
                description=optional_text(description, "description"),
                assigned_to=assigned_to,
                blocks_scheduling=blocks_scheduling,
            ),
        )
        affected = (
            sc.runs_for_scope(
                store,
                scope,
                statuses=("scheduled", "in_progress"),
                starts_at=window["starts_at"],
                ends_at=window["ends_at"],
            )
            if blocks_scheduling
            else []
        )
        sent = notify_maintenance_scheduled(store, window)
        window["notification_ids"] = notification_ids(sent)
        window["affected_runs"] = affected
        window["affected_run_codes"] = [run["code"] for run in affected]
        return window


get_maintenance_window, list_maintenance_windows = read_shapes(
    "maintenance_windows",
    "maintenance_window",
    vo.MAINTENANCE_STATUSES,
    ("code", "description", "scope_code"),
    filters=(
        ("kind", vo.MAINTENANCE_KINDS),
        ("scope_type", vo.ASSET_SCOPES),
        ("scope_code", None),
        ("assigned_to", None),
    ),
    enrich=_enrich,
)


def set_maintenance_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    """Move a window through its lifecycle; completion stamps completed_at."""
    actor, code = require_actor_code(actor, code)
    status = require_choice(status, vo.MAINTENANCE_STATUSES, "status")
    with store.transaction():
        window = store.fetch("maintenance_windows", code, "maintenance_window")
        check_transition(str(window["status"]), status, vo.MAINTENANCE_TRANSITIONS, "maintenance")
        store.conn.execute(
            "UPDATE maintenance_windows SET status = ?, "
            "completed_at = CASE WHEN ? = 'completed' THEN ? ELSE completed_at END, "
            "updated_at = ? WHERE code = ?",
            (status, status, now_text(), now_text(), code),
        )
        store.audit(
            actor,
            "maintenance.status",
            "maintenance_window",
            code,
            **{"from": window["status"]},
            to=status,
        )
        return get_maintenance_window(store, code)


def blocking_windows(
    store: Store, assets: sc.RunAssets, *, starts_text: str, ends_text: str
) -> list[Row]:
    """Live blocking windows overlapping a span, soonest first.

    Shared by run scheduling (first window refuses) and survey
    generation (every window marks its slots as conflicts), so the
    scope-matching rule lives in exactly one literal query.
    """
    params = assets.scope_params()
    params.update({"starts_at": starts_text, "ends_at": ends_text})
    params.update(
        {f"live_{index}": status for index, status in enumerate(vo.MAINTENANCE_LIVE_STATUSES)}
    )
    return store.query(
        "SELECT code, scope_type, scope_code, kind, starts_at, ends_at "
        "FROM maintenance_windows WHERE blocks_scheduling = 1 "
        "AND status IN (:live_0, :live_1) AND "
        "((scope_type = 'site' AND scope_code = :scope_site) "
        "OR (scope_type = 'telescope' AND scope_code = :scope_telescope) "
        "OR (:scope_instrument IS NOT NULL AND scope_type = 'instrument' "
        "AND scope_code = :scope_instrument)) "
        "AND starts_at < :ends_at AND ends_at > :starts_at "
        "ORDER BY starts_at, code",
        params,
    )


def blocking_window_for_run(
    store: Store, assets: sc.RunAssets, *, starts_text: str, ends_text: str
) -> Row | None:
    """The live blocking window covering a run, if any (site scope included)."""
    windows = blocking_windows(store, assets, starts_text=starts_text, ends_text=ends_text)
    return windows[0] if windows else None


def ensure_no_blocking_window(
    store: Store, assets: sc.RunAssets, *, starts_text: str, ends_text: str
) -> None:
    """Refuse run creation/start inside a blocking maintenance window."""
    window = blocking_window_for_run(store, assets, starts_text=starts_text, ends_text=ends_text)
    if window is not None:
        raise conflict(
            "maintenance_blocks_scheduling",
            f"maintenance window {window['code']} ({window['kind']}, "
            f"{window['scope_type']} {window['scope_code']}, "
            f"{window['starts_at']} to {window['ends_at']}) blocks scheduling then",
        )
