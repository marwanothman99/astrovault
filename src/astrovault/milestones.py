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
from astrovault.declarations_funding_releases import (
    MILESTONE_OPEN_STATUSES,
    MILESTONE_STORED_STATUSES,
    MILESTONE_TRANSITIONS,
)
from astrovault.errors import refuse
from astrovault.grants import fetch_live_grant
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.store import Row, Store
from astrovault.validation_dates import (
    derive_effective_status,
    parse_as_of_date,
    parse_date,
    utc_now,
)
from astrovault.validation_numbers import share_bps
from astrovault.validation_text import (
    optional_code,
    optional_text,
    require_actor_code,
    require_choice,
    require_code,
    require_text,
)

_insert = inserter("grant_milestones", "grant_milestone")


def enrich_milestone(row: Row, as_of: date | None = None) -> Row:
    enriched = derive_effective_status(
        row,
        flag="is_overdue",
        derived_status="overdue",
        date_field="due_on",
        open_statuses=MILESTONE_OPEN_STATUSES,
        as_of=as_of,
    )
    moment = as_of or utc_now().date()
    due = parse_date(str(row["due_on"]), "due_on")
    enriched["days_overdue"] = (moment - due).days if enriched["is_overdue"] else 0
    enriched["days_until_due"] = (due - moment).days if not enriched["is_overdue"] else 0
    return enriched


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
    actor, code = require_actor_code(actor, code)
    grant_code = require_code(grant_code, "grant_code")
    due = parse_date(due_on, "due_on")
    values = rc.coded_values(
        code,
        status="pending",
        grant_code=grant_code,
        title=require_text(title, "title"),
        due_on=due.isoformat(),
        evidence_reference=optional_text(evidence_reference, "evidence_reference"),
        notes=optional_text(notes, "notes"),
    )
    with store.transaction():
        fetch_live_grant(store, grant_code)
        row = _insert(store, values, actor, grant=grant_code, due_on=values["due_on"])
        return enrich_milestone(row)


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
    return enrich_milestone(_get(store, code), parse_as_of_date(as_of))


def list_milestones(
    store: Store,
    page: rc.Page | None = None,
    *,
    as_of: str | None = None,
    overdue_only: bool = False,
    **given: object,
) -> tuple[list[Row], int]:
    moment = parse_as_of_date(as_of)
    if overdue_only:
        # Derived-overdue filter as a set-based query, not a page filter.
        status = page.status if page else None
        if status is not None:
            status = require_choice(status, MILESTONE_STORED_STATUSES, "status")
        grant_code = optional_code(given.get("grant_code"), "grant_code")  # type: ignore[arg-type]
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


def _milestone_transition(
    store: Store, actor: str, code: str, target: str, **kwargs: object
) -> Row:
    return enrich_milestone(
        rc.transition(
            store,
            table="grant_milestones",
            label="grant_milestone",
            actor=actor,
            code=code,
            target=target,
            transitions=MILESTONE_TRANSITIONS,
            noun="milestone",
            **kwargs,  # type: ignore[arg-type]
        )
    )


def submit_milestone(store: Store, *, actor: str, code: str, evidence_reference: str = "") -> Row:
    evidence = optional_text(evidence_reference, "evidence_reference")

    def check(row: Row, _actor: str) -> tuple[dict[str, object], dict[str, object]]:
        resolved = require_text(evidence or str(row["evidence_reference"]), "evidence_reference")
        return (
            {"evidence_reference": resolved, "submitted_at": rc.now_text()},
            {"grant": row["grant_code"], "evidence_reference": resolved},
        )

    return _milestone_transition(store, actor, code, "submitted", check=check)


def accept_milestone(store: Store, *, actor: str, code: str) -> Row:
    return _milestone_transition(
        store,
        actor,
        code,
        "accepted",
        values={"accepted_by": actor, "accepted_at": rc.now_text()},
        check=lambda row, _actor: (
            {},
            {"grant": row["grant_code"], "evidence_reference": row["evidence_reference"]},
        ),
    )


def return_milestone(store: Store, *, actor: str, code: str) -> Row:
    """Send a submitted milestone back to pending for more work."""
    return _milestone_transition(
        store,
        actor,
        code,
        "pending",
        values={"submitted_at": None},
        action="grant_milestone.returned",
        check=lambda row, _actor: ({}, {"grant": row["grant_code"]}),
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
        "as_of": parse_as_of_date(as_of).isoformat(),
        "overdue_count": total,
        "milestones": rows,
    }


def milestone_summary(
    store: Store, *, grant_code: str | None = None, as_of: str | None = None
) -> Row:
    """Milestone counts by stored and effective status, plus next due.

    Scoped to one grant when ``grant_code`` is given (which must
    exist), otherwise the whole book. Overdue derives against
    ``as_of`` exactly as in milestone reads; ``next_due`` is the
    earliest open milestone not yet overdue.
    """
    moment = parse_as_of_date(as_of)
    grant_code = optional_code(grant_code, "grant_code")
    if grant_code is not None:
        store.fetch("grants", grant_code, "grant")
    row = store.query_one(
        "SELECT COUNT(*) AS total, "
        "COALESCE(SUM(status = 'pending'), 0) AS pending, "
        "COALESCE(SUM(status = 'submitted'), 0) AS submitted, "
        "COALESCE(SUM(status = 'accepted'), 0) AS accepted, "
        "COALESCE(SUM(status IN ('pending', 'submitted') AND due_on < :as_of), 0) "
        "AS overdue "
        "FROM grant_milestones "
        "WHERE (:grant_code IS NULL OR grant_code = :grant_code)",
        {"as_of": moment.isoformat(), "grant_code": grant_code},
    )
    assert row is not None  # noqa: S101 - aggregate always returns one row
    next_due = store.query_one(
        "SELECT code, grant_code, title, due_on, status FROM grant_milestones "
        "WHERE status IN ('pending', 'submitted') AND due_on >= ? "
        "AND (? IS NULL OR grant_code = ?) ORDER BY due_on, code LIMIT 1",
        (moment.isoformat(), grant_code, grant_code),
    )
    by_grant = store.query(
        "SELECT grant_code, COUNT(*) AS total, "
        "COALESCE(SUM(status = 'accepted'), 0) AS accepted, "
        "COALESCE(SUM(status IN ('pending', 'submitted') AND due_on < :as_of), 0) "
        "AS overdue, "
        "MIN(CASE WHEN status IN ('pending', 'submitted') THEN due_on END) "
        "AS earliest_open_due_on "
        "FROM grant_milestones "
        "WHERE (:grant_code IS NULL OR grant_code = :grant_code) "
        "GROUP BY grant_code ORDER BY overdue DESC, grant_code",
        {"as_of": moment.isoformat(), "grant_code": grant_code},
    )
    accepted = int(row["accepted"])
    total = int(row["total"])
    return {
        "grant_code": grant_code,
        "as_of": moment.isoformat(),
        "total": total,
        "pending": int(row["pending"]),
        "submitted": int(row["submitted"]),
        "accepted": accepted,
        "overdue": int(row["overdue"]),
        "accepted_bps": share_bps(accepted, total),
        "next_due": next_due,
        "by_grant": by_grant,
    }
