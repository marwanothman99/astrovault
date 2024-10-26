"""Review assignments: who owes a review of which proposal, by when.

An assignment binds a panel member to a proposal in the panel's scope.
Eligibility is :func:`astrovault.tac_panels.reviewer_blockers`: PI and
co-investigator segregation plus declared institution/proposal
conflicts. A reviewer who already reviewed the proposal, or already
holds a live (assigned/completed) assignment for it on any panel,
cannot be assigned again; a declined assignment frees the pair.

Status is stored as assigned/completed/declined; ``overdue`` is
derived (assigned and ``due_on`` before the as-of date) and reported
as ``derived_status`` alongside the stored status. Completing an
assignment requires the reviewer's actual review on record and links
it; declining requires a reason. Every mutation is audited.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from astrovault import registry_common as rc
from astrovault import tac_panels
from astrovault import validation as v
from astrovault.declarations import ASSIGNMENT_STATUSES, ASSIGNMENT_TRANSITIONS
from astrovault.errors import ConflictError, PermissionDeniedError, StateError
from astrovault.store import Row, Store


def _enrich(row: Row, as_of: date) -> Row:
    overdue = row["status"] == "assigned" and str(row["due_on"]) < as_of.isoformat()
    row["overdue"] = overdue
    row["derived_status"] = "overdue" if overdue else row["status"]
    return row


def _fetch_assignment(store: Store, assignment_id: int, as_of: date) -> Row:
    return _enrich(rc.fetch_by_id(store, "review_assignments", assignment_id, "assignment"), as_of)


def _check_assignable(store: Store, *, panel: Row, proposal: Row, reviewer_code: str) -> None:
    """Scope, membership, segregation/conflicts, and duplicates."""
    if not tac_panels.proposal_in_panel_scope(panel, proposal):
        raise ConflictError(
            f"proposal {proposal['code']} is outside panel {panel['code']} scope "
            f"(cycle {panel['cycle_code']}, category {panel['science_category'] or 'all'})",
            code="proposal_outside_panel_scope",
        )
    if proposal["status"] not in ("submitted", "under_review"):
        raise StateError(
            f"proposal {proposal['code']} is {proposal['status']}; "
            "only submitted proposals are assigned for review",
            code="proposal_not_submitted",
        )
    member = store.query_one(
        "SELECT investigator_code FROM panel_members "
        "WHERE panel_code = ? AND investigator_code = ?",
        (panel["code"], reviewer_code),
    )
    if member is None:
        raise ConflictError(
            f"investigator {reviewer_code} is not on panel {panel['code']}",
            code="panel_member_missing",
        )
    reviewer = store.fetch("investigators", reviewer_code, "investigator")
    if reviewer["status"] != "active":
        raise ConflictError(
            f"reviewer {reviewer_code} is {reviewer['status']}", code="reviewer_not_active"
        )
    blockers = tac_panels.reviewer_blockers(
        store, panel_code=str(panel["code"]), proposal=proposal, reviewer_code=reviewer_code
    )
    if blockers:
        raise PermissionDeniedError(
            f"investigator {reviewer_code} cannot review {proposal['code']}: "
            + ", ".join(blockers),
            code="reviewer_conflict_of_interest",
        )
    reviewed = store.query_one(
        "SELECT id FROM reviews WHERE proposal_code = ? AND reviewer_code = ?",
        (proposal["code"], reviewer_code),
    )
    if reviewed is not None:
        raise ConflictError(
            f"investigator {reviewer_code} has already reviewed {proposal['code']}",
            code="review_exists",
        )
    live = store.query_one(
        "SELECT id, panel_code FROM review_assignments WHERE proposal_code = ? "
        "AND reviewer_code = ? AND status IN ('assigned', 'completed')",
        (proposal["code"], reviewer_code),
    )
    if live is not None:
        raise ConflictError(
            f"investigator {reviewer_code} already holds assignment {live['id']} "
            f"for {proposal['code']} on panel {live['panel_code']}",
            code="assignment_exists",
        )


def _insert_assignment(
    store: Store,
    *,
    actor: str,
    panel_code: str,
    proposal_code: str,
    reviewer_code: str,
    due_on: str,
) -> int:
    try:
        return rc.insert_row(
            store,
            "review_assignments",
            {
                "panel_code": panel_code,
                "proposal_code": proposal_code,
                "reviewer_code": reviewer_code,
                "status": "assigned",
                "due_on": due_on,
                "assigned_by": actor,
            },
        )
    except sqlite3.IntegrityError as exc:
        raise ConflictError(
            f"investigator {reviewer_code} already holds a live assignment " f"for {proposal_code}",
            code="assignment_exists",
        ) from exc


def assign_review(
    store: Store,
    *,
    actor: str,
    panel_code: str,
    proposal_code: str,
    reviewer_code: str,
    due_on: str,
) -> Row:
    actor = v.require_actor(actor)
    panel_code = v.require_code(panel_code, "panel_code")
    proposal_code = v.require_code(proposal_code, "proposal_code")
    reviewer_code = v.require_code(reviewer_code, "reviewer_code")
    due = v.parse_date(due_on, "due_on")
    with store.transaction():
        panel = tac_panels.require_active_panel(store, panel_code)
        proposal = store.fetch("proposals", proposal_code, "proposal")
        _check_assignable(store, panel=panel, proposal=proposal, reviewer_code=reviewer_code)
        assignment_id = _insert_assignment(
            store,
            actor=actor,
            panel_code=panel_code,
            proposal_code=proposal_code,
            reviewer_code=reviewer_code,
            due_on=due.isoformat(),
        )
        store.audit(
            actor,
            "assignment.assign",
            "panel",
            panel_code,
            {"assignment": assignment_id, "proposal": proposal_code, "reviewer": reviewer_code},
        )
        return _fetch_assignment(store, assignment_id, v.utc_now().date())


def get_assignment(store: Store, assignment_id: int, *, as_of: str | None = None) -> Row:
    assignment_id = v.require_int(assignment_id, "assignment_id", minimum=1, maximum=10**12)
    on = v.parse_date(as_of, "as_of") if as_of else v.utc_now().date()
    return _fetch_assignment(store, assignment_id, on)


def list_assignments(
    store: Store,
    *,
    panel_code: str | None = None,
    proposal_code: str | None = None,
    reviewer_code: str | None = None,
    status: str | None = None,
    as_of: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    status = v.optional_choice(status, ASSIGNMENT_STATUSES, "status")
    on = v.parse_date(as_of, "as_of") if as_of else v.utc_now().date()
    where = ""
    params: dict[str, object] = {}
    if status == "overdue":
        where = "status = 'assigned' AND due_on < :as_of"
        params["as_of"] = on.isoformat()
        status = None
    rows, total = rc.paged_table(
        store,
        "review_assignments",
        where=where,
        params=params,
        equals={
            "panel_code": v.optional_code(panel_code, "panel_code"),
            "proposal_code": v.optional_code(proposal_code, "proposal_code"),
            "reviewer_code": v.optional_code(reviewer_code, "reviewer_code"),
            "status": status,
        },
        order_by="due_on, id",
        limit=limit,
        offset=offset,
    )
    return [_enrich(row, on) for row in rows], total


def complete_assignment(store: Store, *, actor: str, assignment_id: int) -> Row:
    actor = v.require_actor(actor)
    assignment_id = v.require_int(assignment_id, "assignment_id", minimum=1, maximum=10**12)
    with store.transaction():
        assignment = rc.fetch_by_id(store, "review_assignments", assignment_id, "assignment")
        rc.check_transition(
            str(assignment["status"]),
            "completed",
            ASSIGNMENT_TRANSITIONS,
            "assignment",
        )
        review = store.query_one(
            "SELECT id FROM reviews WHERE proposal_code = ? AND reviewer_code = ?",
            (assignment["proposal_code"], assignment["reviewer_code"]),
        )
        if review is None:
            raise ConflictError(
                f"assignment {assignment_id} cannot complete: reviewer "
                f"{assignment['reviewer_code']} has no review of "
                f"{assignment['proposal_code']} on record",
                code="assignment_review_required",
            )
        rc.update_row(
            store,
            "review_assignments",
            assignment_id,
            {
                "status": "completed",
                "review_id": int(review["id"]),
                "completed_at": rc.now_text(),
            },
        )
        store.audit(
            actor,
            "assignment.complete",
            "panel",
            str(assignment["panel_code"]),
            {"assignment": assignment_id, "review": int(review["id"])},
        )
        return _fetch_assignment(store, assignment_id, v.utc_now().date())


def decline_assignment(store: Store, *, actor: str, assignment_id: int, reason: str) -> Row:
    actor = v.require_actor(actor)
    assignment_id = v.require_int(assignment_id, "assignment_id", minimum=1, maximum=10**12)
    reason = v.require_text(reason, "reason")
    with store.transaction():
        assignment = rc.fetch_by_id(store, "review_assignments", assignment_id, "assignment")
        rc.check_transition(
            str(assignment["status"]),
            "declined",
            ASSIGNMENT_TRANSITIONS,
            "assignment",
        )
        rc.update_row(
            store,
            "review_assignments",
            assignment_id,
            {"status": "declined", "decline_reason": reason, "declined_at": rc.now_text()},
        )
        store.audit(
            actor,
            "assignment.decline",
            "panel",
            str(assignment["panel_code"]),
            {"assignment": assignment_id, "reason": reason},
        )
        return _fetch_assignment(store, assignment_id, v.utc_now().date())


def _existing_reviewer_codes(store: Store, proposal_code: str) -> set[str]:
    """Reviewers already covering a proposal: reviews plus live assignments."""
    rows = store.query(
        "SELECT reviewer_code FROM reviews WHERE proposal_code = ? "
        "UNION SELECT reviewer_code FROM review_assignments "
        "WHERE proposal_code = ? AND status IN ('assigned', 'completed')",
        (proposal_code, proposal_code),
    )
    return {str(row["reviewer_code"]) for row in rows}


def auto_assign_reviews(
    store: Store,
    *,
    actor: str,
    panel_code: str,
    due_on: str,
    buffer: int = 0,
) -> dict[str, object]:
    """Deterministically balance review assignments across a panel.

    Proposals are visited in code order (submitted or under review, in
    the panel's cycle/category scope). Each proposal is topped up to
    ``min_reviews + buffer`` distinct reviewers, counting reviews
    already on record and live assignments on any panel. Every slot
    goes to the least-loaded eligible member (load = live assignments
    on this panel, including ones just made), ties broken by
    investigator code, so the same database always yields the same
    assignments. Eligibility excludes segregation/conflict blockers,
    inactive investigators, and reviewers already covering the
    proposal. Proposals that cannot reach the target are reported in
    ``unassignable`` with the shortfall and exclusion counts; the
    assignments that could be made still stand (the CLI exits 1).
    """
    actor = v.require_actor(actor)
    panel_code = v.require_code(panel_code, "panel_code")
    due = v.parse_date(due_on, "due_on")
    buffer = v.require_int(buffer, "buffer", minimum=0, maximum=20)
    with store.transaction():
        panel = tac_panels.require_active_panel(store, panel_code)
        cycle = store.fetch("observing_cycles", str(panel["cycle_code"]), "cycle")
        target = int(cycle["min_reviews"]) + buffer
        members = tac_panels.panel_member_codes(store, panel_code)
        loads = {code: 0 for code in members}
        for row in store.query(
            "SELECT reviewer_code, COUNT(*) AS n FROM review_assignments "
            "WHERE panel_code = ? AND status IN ('assigned', 'completed') "
            "GROUP BY reviewer_code",
            (panel_code,),
        ):
            if str(row["reviewer_code"]) in loads:
                loads[str(row["reviewer_code"])] = int(row["n"])
        proposals = store.query(
            "SELECT * FROM proposals WHERE cycle_code = ? "
            "AND status IN ('submitted', 'under_review') "
            "AND (? IS NULL OR science_category = ?) ORDER BY code",
            (panel["cycle_code"], panel["science_category"], panel["science_category"]),
        )
        assigned: list[Row] = []
        unassignable: list[dict[str, object]] = []
        for proposal in proposals:
            covering = _existing_reviewer_codes(store, str(proposal["code"]))
            needed = target - len(covering)
            excluded: dict[str, int] = {}
            made = 0
            while needed > 0:
                candidates: list[str] = []
                for code in members:
                    if code in covering:
                        excluded["already-covering"] = excluded.get("already-covering", 0) + 1
                        continue
                    person = store.fetch("investigators", code, "investigator")
                    if person["status"] != "active":
                        excluded["not-active"] = excluded.get("not-active", 0) + 1
                        continue
                    blockers = tac_panels.reviewer_blockers(
                        store, panel_code=panel_code, proposal=proposal, reviewer_code=code
                    )
                    if blockers:
                        for blocker in blockers:
                            excluded[blocker] = excluded.get(blocker, 0) + 1
                        continue
                    candidates.append(code)
                if not candidates:
                    break
                chosen = min(candidates, key=lambda code: (loads[code], code))
                assignment_id = _insert_assignment(
                    store,
                    actor=actor,
                    panel_code=panel_code,
                    proposal_code=str(proposal["code"]),
                    reviewer_code=chosen,
                    due_on=due.isoformat(),
                )
                loads[chosen] += 1
                covering.add(chosen)
                needed -= 1
                made += 1
                assigned.append(_fetch_assignment(store, assignment_id, v.utc_now().date()))
            if needed > 0:
                unassignable.append(
                    {
                        "proposal_code": proposal["code"],
                        "target_reviews": target,
                        "covering_reviewers": len(covering),
                        "assigned_now": made,
                        "shortfall": needed,
                        "excluded": excluded,
                        "reason": (
                            f"only {len(covering)} eligible reviewer(s) cover "
                            f"{proposal['code']}; target is {target}"
                        ),
                    }
                )
        store.audit(
            actor,
            "assignment.auto_assign",
            "panel",
            panel_code,
            {
                "target": target,
                "buffer": buffer,
                "assigned": len(assigned),
                "unassignable": len(unassignable),
            },
        )
        return {
            "panel_code": panel_code,
            "cycle_code": panel["cycle_code"],
            "target_reviews": target,
            "buffer": buffer,
            "due_on": due.isoformat(),
            "assigned": assigned,
            "assigned_count": len(assigned),
            "unassignable": unassignable,
            "unassignable_count": len(unassignable),
            "loads": [{"reviewer_code": code, "load": loads[code]} for code in members],
        }
