"""Time Allocation Committee panels, membership, and declared conflicts.

A panel belongs to one observing cycle and optionally scopes itself to
one science category (``None`` covers every category in the cycle).
The chair named at creation becomes the chair member atomically; a
panel activates only with at least two members, and a dissolved panel
accepts no membership, conflict, assignment, or recommendation change.

Conflict declarations name exactly one institution or one proposal.
They are consulted, together with PI/co-investigator segregation, by
:func:`reviewer_blockers` — the single eligibility definition manual
assignment, auto-assignment, and (for segregation) review itself share
in spirit: a member is blocked when they are the PI or a
co-investigator, when they declared a conflict with the proposal, or
when they declared a conflict with the institution of the PI or of any
co-investigator.
"""

from __future__ import annotations

import sqlite3

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import (
    PANEL_MEMBER_ROLES,
    PANEL_STATUSES,
    PANEL_TRANSITIONS,
    SCIENCE_CATEGORIES,
)
from astrovault.errors import ConflictError, StateError, ValidationError
from astrovault.registry_shapes import getter, insert_audited, lister
from astrovault.store import Row, Store

MIN_PANEL_MEMBERS = 2


def _require_active_investigator(store: Store, code: str, label: str) -> Row:
    person = store.fetch("investigators", code, "investigator")
    if person["status"] != "active":
        raise ConflictError(f"{label} {code} is {person['status']}", code=f"{label}_not_active")
    return person


def create_panel(
    store: Store,
    *,
    actor: str,
    code: str,
    cycle_code: str,
    name: str,
    chair_code: str,
    science_category: str | None = None,
    notes: str = "",
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    cycle_code = v.require_code(cycle_code, "cycle_code")
    chair_code = v.require_code(chair_code, "chair_code")
    values: dict[str, object] = {
        "code": code,
        "cycle_code": cycle_code,
        "name": v.require_text(name, "name"),
        "science_category": v.optional_choice(
            science_category, SCIENCE_CATEGORIES, "science_category"
        ),
        "chair_code": chair_code,
        "status": "forming",
        "notes": v.optional_text(notes, "notes"),
    }
    with store.transaction():
        rc.ensure_absent(store, "tac_panels", code, "panel")
        cycle = store.fetch("observing_cycles", cycle_code, "cycle")
        if cycle["status"] == "closed":
            raise StateError(f"cycle {cycle_code} is closed", code="cycle_closed")
        _require_active_investigator(store, chair_code, "chair")
        row = insert_audited(
            store,
            "tac_panels",
            "panel",
            values,
            actor=actor,
            detail={"cycle": cycle_code, "chair": chair_code, "category": science_category},
        )
        rc.insert_row(
            store,
            "panel_members",
            {"panel_code": code, "investigator_code": chair_code, "role": "chair"},
            stamp_updated=False,
        )
        return row


get_panel = getter("tac_panels", "panel")

list_panels = lister(
    "tac_panels",
    PANEL_STATUSES,
    ("code", "name"),
    filters=(
        ("cycle_code", None),
        ("science_category", SCIENCE_CATEGORIES),
        ("chair_code", None),
    ),
)


def _panel_guard(store: Store, panel: Row, target: str) -> None:
    if target == "active":
        row = store.query_one(
            "SELECT COUNT(*) AS n FROM panel_members WHERE panel_code = ?", (panel["code"],)
        )
        members = int(row["n"]) if row else 0
        if members < MIN_PANEL_MEMBERS:
            raise ConflictError(
                f"panel {panel['code']} has {members} member(s); activation needs "
                f"at least {MIN_PANEL_MEMBERS} including the chair",
                code="panel_too_small",
            )
        cycle = store.fetch("observing_cycles", str(panel["cycle_code"]), "cycle")
        if cycle["status"] == "closed":
            raise StateError(f"cycle {cycle['code']} is closed", code="cycle_closed")


def set_panel_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    return rc.set_status(
        store,
        actor=actor,
        table="tac_panels",
        label="panel",
        code=code,
        status=status,
        statuses=PANEL_STATUSES,
        transitions=PANEL_TRANSITIONS,
        audit_action="panel.status",
        guard=_panel_guard,
    )


def require_live_panel(store: Store, panel_code: str) -> Row:
    """Fetch a panel that may still change (not dissolved)."""
    panel = store.fetch("tac_panels", panel_code, "panel")
    if panel["status"] == "dissolved":
        raise StateError(f"panel {panel_code} is dissolved", code="panel_dissolved")
    return panel


def require_active_panel(store: Store, panel_code: str) -> Row:
    """Fetch an active panel: assignments and recommendations need one."""
    panel = store.fetch("tac_panels", panel_code, "panel")
    if panel["status"] != "active":
        raise StateError(
            f"panel {panel_code} is {panel['status']}; this needs an active panel",
            code="panel_not_active",
        )
    return panel


def add_panel_member(
    store: Store,
    *,
    actor: str,
    panel_code: str,
    investigator_code: str,
    role: str = "member",
) -> Row:
    actor = v.require_actor(actor)
    panel_code = v.require_code(panel_code, "panel_code")
    investigator_code = v.require_code(investigator_code, "investigator_code")
    role = v.require_choice(role, PANEL_MEMBER_ROLES, "role")
    with store.transaction():
        require_live_panel(store, panel_code)
        person = _require_active_investigator(store, investigator_code, "investigator")
        if role == "chair":
            raise ConflictError(
                "the chair is named at panel creation; add further members as member",
                code="panel_chair_exists",
            )
        try:
            rc.insert_row(
                store,
                "panel_members",
                {"panel_code": panel_code, "investigator_code": investigator_code, "role": role},
                stamp_updated=False,
            )
        except sqlite3.IntegrityError as exc:
            raise ConflictError(
                f"investigator {investigator_code} is already on panel {panel_code}",
                code="panel_member_exists",
            ) from exc
        store.audit(
            actor, "panel.add_member", "panel", panel_code, {"investigator": investigator_code}
        )
        return {
            "panel_code": panel_code,
            "investigator_code": investigator_code,
            "full_name": person["full_name"],
            "institution_code": person["institution_code"],
            "role": role,
        }


def remove_panel_member(
    store: Store, *, actor: str, panel_code: str, investigator_code: str
) -> Row:
    actor = v.require_actor(actor)
    panel_code = v.require_code(panel_code, "panel_code")
    investigator_code = v.require_code(investigator_code, "investigator_code")
    with store.transaction():
        panel = require_live_panel(store, panel_code)
        member = store.query_one(
            "SELECT role FROM panel_members WHERE panel_code = ? AND investigator_code = ?",
            (panel_code, investigator_code),
        )
        if member is None:
            raise ConflictError(
                f"investigator {investigator_code} is not on panel {panel_code}",
                code="panel_member_missing",
            )
        if member["role"] == "chair" or investigator_code == panel["chair_code"]:
            raise ConflictError(
                f"investigator {investigator_code} chairs panel {panel_code} "
                "and cannot be removed",
                code="panel_chair_removal",
            )
        live = store.query_one(
            "SELECT COUNT(*) AS n FROM review_assignments WHERE panel_code = ? "
            "AND reviewer_code = ? AND status = 'assigned'",
            (panel_code, investigator_code),
        )
        if live and int(live["n"]) > 0:
            raise ConflictError(
                f"investigator {investigator_code} holds {live['n']} assigned "
                f"review(s) on panel {panel_code}; decline or complete them first",
                code="panel_member_has_assignments",
            )
        store.conn.execute(
            "DELETE FROM panel_members WHERE panel_code = ? AND investigator_code = ?",
            (panel_code, investigator_code),
        )
        store.conn.execute(
            "DELETE FROM member_conflicts WHERE panel_code = ? AND investigator_code = ?",
            (panel_code, investigator_code),
        )
        store.audit(
            actor, "panel.remove_member", "panel", panel_code, {"investigator": investigator_code}
        )
        return {"panel_code": panel_code, "investigator_code": investigator_code, "removed": True}


def list_panel_members(store: Store, panel_code: str) -> tuple[list[Row], int]:
    panel_code = v.require_code(panel_code, "panel_code")
    store.fetch("tac_panels", panel_code, "panel")
    rows = store.query(
        "SELECT m.panel_code, m.investigator_code, i.full_name, i.institution_code, "
        "m.role, m.created_at FROM panel_members m "
        "JOIN investigators i ON i.code = m.investigator_code "
        "WHERE m.panel_code = ? ORDER BY m.role, m.investigator_code",
        (panel_code,),
    )
    return rows, len(rows)


def panel_member_codes(store: Store, panel_code: str) -> list[str]:
    """Current member codes in deterministic (code) order."""
    rows = store.query(
        "SELECT investigator_code FROM panel_members WHERE panel_code = ? "
        "ORDER BY investigator_code",
        (panel_code,),
    )
    return [str(row["investigator_code"]) for row in rows]


def declare_conflict(
    store: Store,
    *,
    actor: str,
    panel_code: str,
    investigator_code: str,
    reason: str,
    institution_code: str | None = None,
    proposal_code: str | None = None,
) -> Row:
    actor = v.require_actor(actor)
    panel_code = v.require_code(panel_code, "panel_code")
    investigator_code = v.require_code(investigator_code, "investigator_code")
    institution_code = v.optional_code(institution_code, "institution_code")
    proposal_code = v.optional_code(proposal_code, "proposal_code")
    reason = v.require_text(reason, "reason")
    if (institution_code is None) == (proposal_code is None):
        raise ValidationError(
            "declare a conflict with exactly one of --institution or --proposal",
            code="conflict_target_required",
        )
    with store.transaction():
        require_live_panel(store, panel_code)
        member = store.query_one(
            "SELECT investigator_code FROM panel_members "
            "WHERE panel_code = ? AND investigator_code = ?",
            (panel_code, investigator_code),
        )
        if member is None:
            raise ConflictError(
                f"investigator {investigator_code} is not on panel {panel_code}; "
                "only members declare panel conflicts",
                code="panel_member_missing",
            )
        if institution_code is not None:
            store.fetch("institutions", institution_code, "institution")
        if proposal_code is not None:
            store.fetch("proposals", proposal_code, "proposal")
        try:
            conflict_id = rc.insert_row(
                store,
                "member_conflicts",
                {
                    "panel_code": panel_code,
                    "investigator_code": investigator_code,
                    "institution_code": institution_code,
                    "proposal_code": proposal_code,
                    "reason": reason,
                },
                stamp_updated=False,
            )
        except sqlite3.IntegrityError as exc:
            raise ConflictError(
                f"investigator {investigator_code} already declared this conflict "
                f"on panel {panel_code}",
                code="member_conflict_exists",
            ) from exc
        store.audit(
            actor,
            "panel.declare_conflict",
            "panel",
            panel_code,
            {
                "investigator": investigator_code,
                "institution": institution_code,
                "proposal": proposal_code,
            },
        )
        row = store.query_one("SELECT * FROM member_conflicts WHERE id = ?", (conflict_id,))
        assert row is not None  # noqa: S101 - just inserted in this transaction
        return row


def list_conflicts(
    store: Store, panel_code: str, *, limit: int = 100, offset: int = 0
) -> tuple[list[Row], int]:
    panel_code = v.require_code(panel_code, "panel_code")
    store.fetch("tac_panels", panel_code, "panel")
    return rc.paged_table(
        store,
        "member_conflicts",
        equals={"panel_code": panel_code},
        order_by="id",
        limit=limit,
        offset=offset,
    )


def remove_conflict(store: Store, *, actor: str, conflict_id: int) -> Row:
    actor = v.require_actor(actor)
    conflict_id = v.require_int(conflict_id, "conflict_id", minimum=1, maximum=10**12)
    with store.transaction():
        row = rc.fetch_by_id(store, "member_conflicts", conflict_id, "conflict")
        require_live_panel(store, str(row["panel_code"]))
        store.conn.execute("DELETE FROM member_conflicts WHERE id = ?", (conflict_id,))
        store.audit(
            actor,
            "panel.remove_conflict",
            "panel",
            str(row["panel_code"]),
            {"conflict": conflict_id, "investigator": row["investigator_code"]},
        )
        return {**row, "removed": True}


def proposal_in_panel_scope(panel: Row, proposal: Row) -> bool:
    """Same cycle, and the panel category (when set) matches."""
    if proposal["cycle_code"] != panel["cycle_code"]:
        return False
    category = panel["science_category"]
    return category is None or category == proposal["science_category"]


def segregation_blockers(store: Store, *, proposal: Row, reviewer_code: str) -> list[str]:
    """PI/co-investigator segregation, shared by review and assignment."""
    blockers: list[str] = []
    if reviewer_code == proposal["pi_code"]:
        blockers.append("principal-investigator")
    co = store.query_one(
        "SELECT investigator_code FROM proposal_co_investigators "
        "WHERE proposal_code = ? AND investigator_code = ?",
        (proposal["code"], reviewer_code),
    )
    if co is not None:
        blockers.append("co-investigator")
    return blockers


def reviewer_blockers(
    store: Store, *, panel_code: str, proposal: Row, reviewer_code: str
) -> list[str]:
    """Why ``reviewer_code`` may not review ``proposal`` on this panel.

    Empty means eligible. Segregation (PI/co-investigator) and declared
    conflicts (the proposal itself, or the institution of the PI or any
    co-investigator) are reported as stable reason strings so manual
    assignment can refuse with the first and auto-assignment can count
    exclusions per proposal.
    """
    blockers = segregation_blockers(store, proposal=proposal, reviewer_code=reviewer_code)
    co = store.query(
        "SELECT i.institution_code FROM proposal_co_investigators c "
        "JOIN investigators i ON i.code = c.investigator_code WHERE c.proposal_code = ?",
        (proposal["code"],),
    )
    pi = store.fetch("investigators", str(proposal["pi_code"]), "investigator")
    institutions = {str(pi["institution_code"])} | {str(row["institution_code"]) for row in co}
    conflicts = store.query(
        "SELECT institution_code, proposal_code FROM member_conflicts "
        "WHERE panel_code = ? AND investigator_code = ?",
        (panel_code, reviewer_code),
    )
    for conflict in conflicts:
        if conflict["proposal_code"] == proposal["code"]:
            blockers.append("declared-proposal-conflict")
        elif conflict["institution_code"] in institutions:
            blockers.append("declared-institution-conflict")
    return sorted(set(blockers))
