"""Grant milestones and deliverables.

A milestone is owed by a live (draft or active) grant on a due date.
Submitting requires an evidence reference (report identifier, archive
path, DOI, …) so acceptance is never evidence-free; a submitted
milestone may be sent back to pending, which clears the submission
stamp but keeps the evidence for resubmission. ``overdue`` is
derived, never stored: a pending or submitted milestone past its due
date reports ``effective_status`` overdue and ``is_overdue`` true
against a date (default today, UTC), and the overdue report lists
every such milestone set-based, exiting 1 while any stand. Grant
completion gating on accepted milestones lives in ``grants``.
"""

from __future__ import annotations

from datetime import date

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.agreements import parse_as_of
from astrovault.declarations import (
    MILESTONE_OPEN_STATUSES,
    MILESTONE_STORED_STATUSES,
    MILESTONE_TRANSITIONS,
)
from astrovault.errors import refuse
from astrovault.grants import fetch_live_grant
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.store import Row, Store

_insert = inserter("grant_milestones", "grant_milestone")


def enrich_milestone(row: Row, as_of: date) -> Row:
    overdue = row["status"] in MILESTONE_OPEN_STATUSES and str(row["due_on"]) < as_of.isoformat()
    row["is_overdue"] = overdue
    row["effective_status"] = "overdue" if overdue else row["status"]
    row["overdue_as_of"] = as_of.isoformat()
    return row


def create_milestone(
    store: Store,
    *,
    actor: str,
    code: str,
    grant_code: str,
    title: str,
    due_on: str,
    evidence_reference: str = "",
    notes: str = "",
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    grant_code = v.require_code(grant_code, "grant_code")
    due = v.parse_date(due_on, "due_on")
    values = rc.coded_values(
        code,
        "pending",
        grant_code=grant_code,
        title=v.require_text(title, "title"),
        due_on=due.isoformat(),
        evidence_reference=v.optional_text(evidence_reference, "evidence_reference"),
        notes=v.optional_text(notes, "notes"),
    )
    with store.transaction():
        rc.ensure_absent(store, "grant_milestones", code, "grant_milestone")
        fetch_live_grant(store, grant_code)
        row = _insert(store, values, actor, grant=grant_code, due_on=values["due_on"])
        return enrich_milestone(row, parse_as_of(None))


_get, _list, _set_status = entity_shapes(
    "grant_milestones",
    "grant_milestone",
    MILESTONE_STORED_STATUSES,
    MILESTONE_TRANSITIONS,
    ("code", "title", "evidence_reference", "notes"),
    filters=(("grant_code", None),),
    parent=("grant_code", "grants", "grant"),
)


def get_milestone(store: Store, code: str, *, as_of: str | None = None) -> Row:
    return enrich_milestone(_get(store, code), parse_as_of(as_of))


def list_milestones(
    store: Store,
    page: rc.Page | None = None,
    *,
    as_of: str | None = None,
    overdue_only: bool = False,
    **given: object,
) -> tuple[list[Row], int]:
    moment = parse_as_of(as_of)
    if overdue_only:
        # Derived-overdue filter as a set-based query, not a page filter.
        status = page.status if page else None
        if status is not None:
            status = v.require_choice(status, MILESTONE_STORED_STATUSES, "status")
        grant_code = v.optional_code(given.get("grant_code"), "grant_code")  # type: ignore[arg-type]
        if set(given) - {"grant_code"}:
            unknown = ", ".join(sorted(set(given) - {"grant_code"}))
            raise refuse("unknown_filter", f"unknown list filter(s): {unknown}")
        if grant_code is not None:
            store.fetch("grants", grant_code, "grant")
        limit, offset = rc.page_bounds(page.limit if page else 100, page.offset if page else 0)
        rows, total = rc.paged_table(
            store,
            "grant_milestones",
            where=(
                "WHERE status IN ('pending', 'submitted') AND due_on < :as_of "
                "AND (:status IS NULL OR status = :status) "
                "AND (:grant_code IS NULL OR grant_code = :grant_code)"
            ),
            params={"as_of": moment.isoformat(), "status": status, "grant_code": grant_code},
            order_by="due_on, code",
            page=(limit, offset),
        )
        return [enrich_milestone(row, moment) for row in rows], total
    rows, total = _list(store, page, **given)
    return [enrich_milestone(row, moment) for row in rows], total


def _apply(
    store: Store,
    actor: str,
    code: str,
    values: dict[str, object],
    action: str,
    detail: dict[str, object],
) -> Row:
    rc.update_row(store, "grant_milestones", code, values)
    store.audit_action(actor, action, code, detail)
    return enrich_milestone(
        store.fetch("grant_milestones", code, "grant_milestone"), parse_as_of(None)
    )


def submit_milestone(store: Store, *, actor: str, code: str, evidence_reference: str = "") -> Row:
    actor, code = v.require_actor_code(actor, code)
    evidence = v.optional_text(evidence_reference, "evidence_reference")
    with store.transaction():
        row = store.fetch("grant_milestones", code, "grant_milestone")
        rc.check_transition(str(row["status"]), "submitted", MILESTONE_TRANSITIONS, "milestone")
        evidence = evidence or str(row["evidence_reference"])
        evidence = v.require_text(evidence, "evidence_reference")
        return _apply(
            store,
            actor,
            code,
            {
                "status": "submitted",
                "evidence_reference": evidence,
                "submitted_at": rc.now_text(),
            },
            "grant_milestone.submitted",
            {"grant": row["grant_code"], "evidence_reference": evidence},
        )


def accept_milestone(store: Store, *, actor: str, code: str) -> Row:
    actor, code = v.require_actor_code(actor, code)
    with store.transaction():
        row = store.fetch("grant_milestones", code, "grant_milestone")
        rc.check_transition(str(row["status"]), "accepted", MILESTONE_TRANSITIONS, "milestone")
        return _apply(
            store,
            actor,
            code,
            {"status": "accepted", "accepted_by": actor, "accepted_at": rc.now_text()},
            "grant_milestone.accepted",
            {"grant": row["grant_code"], "evidence_reference": row["evidence_reference"]},
        )


def return_milestone(store: Store, *, actor: str, code: str) -> Row:
    """Send a submitted milestone back to pending for more work."""
    actor, code = v.require_actor_code(actor, code)
    with store.transaction():
        row = store.fetch("grant_milestones", code, "grant_milestone")
        rc.check_transition(str(row["status"]), "pending", MILESTONE_TRANSITIONS, "milestone")
        return _apply(
            store,
            actor,
            code,
            {"status": "pending", "submitted_at": None},
            "grant_milestone.returned",
            {"grant": row["grant_code"]},
        )


def overdue_report(
    store: Store,
    *,
    as_of: str | None = None,
    grant_code: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> Row:
    """Every overdue milestone (derived), oldest due first; exit-1 payload."""
    rows, total = list_milestones(
        store,
        rc.Page(limit=limit, offset=offset),
        as_of=as_of,
        overdue_only=True,
        grant_code=grant_code,
    )
    return {
        "as_of": parse_as_of(as_of).isoformat(),
        "overdue_count": total,
        "milestones": rows,
    }
