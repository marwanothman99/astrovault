"""Proposals for observing time, their co-investigators, and decisions.

Rules, each re-read inside the write transaction:

- Creation needs an active principal investigator and a cycle that is not
  closed; requested hours must be positive and within the cycle cap.
- Co-investigators join only while the proposal is a draft; the PI cannot
  also be a co-investigator and duplicates conflict.
- Submission needs the cycle open and a non-blank abstract.
- A decision (accept/reject) needs the cycle in review and at least the
  cycle's ``min_reviews`` reviews on record.
- Withdrawal is possible from draft, submitted, or under_review only.
"""

from __future__ import annotations

import sqlite3

from astrovault.declarations import PROPOSAL_STATUSES, PROPOSAL_TRANSITIONS, SCIENCE_CATEGORIES
from astrovault.errors import ConflictError, StateError, ValidationError
from astrovault.registry_common import check_transition, ensure_absent, list_rows, now_text
from astrovault.store import Row, Store
from astrovault.validation import (
    optional_text,
    require_actor,
    require_choice,
    require_code,
    require_float,
    require_text,
)

MAX_REQUESTED_HOURS = 100_000.0
DECISIONS = ("accepted", "rejected")


def create_proposal(
    store: Store,
    *,
    actor: str,
    code: str,
    cycle_code: str,
    pi_code: str,
    title: str,
    science_category: str,
    requested_hours: float,
    abstract: str = "",
) -> Row:
    actor = require_actor(actor)
    code = require_code(code)
    cycle_code = require_code(cycle_code, "cycle_code")
    pi_code = require_code(pi_code, "pi_code")
    values = (
        code,
        cycle_code,
        pi_code,
        require_text(title, "title", max_length=300),
        optional_text(abstract, "abstract", max_length=10_000),
        require_choice(science_category, SCIENCE_CATEGORIES, "science_category"),
        require_float(
            requested_hours, "requested_hours", minimum=0.01, maximum=MAX_REQUESTED_HOURS
        ),
    )
    with store.transaction():
        ensure_absent(store, "proposals", code, "proposal")
        cycle = store.fetch("observing_cycles", cycle_code, "cycle")
        if cycle["status"] == "closed":
            raise StateError(f"cycle {cycle_code} is closed", code="cycle_closed")
        pi = store.fetch("investigators", pi_code, "investigator")
        if pi["role"] != "principal-investigator":
            raise ConflictError(
                f"investigator {pi_code} has role {pi['role']}; "
                "only a principal-investigator may lead a proposal",
                code="pi_role_required",
            )
        if pi["status"] != "active":
            raise ConflictError(
                f"principal investigator {pi_code} is {pi['status']}",
                code="pi_not_active",
            )
        if values[6] > float(cycle["max_requested_hours"]):
            raise ValidationError(
                f"requested_hours {values[6]} exceeds cycle cap "
                f"{cycle['max_requested_hours']} for {cycle_code}",
                code="exceeds_cycle_cap",
            )
        stamp = now_text()
        store.conn.execute(
            "INSERT INTO proposals(code, cycle_code, pi_code, title, abstract, "
            "science_category, requested_hours, status, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'draft', ?, ?)",
            (*values, stamp, stamp),
        )
        store.audit(
            actor, "proposal.create", "proposal", code, {"cycle": cycle_code, "pi": pi_code}
        )
        return store.fetch("proposals", code, "proposal")


def get_proposal(store: Store, code: str) -> Row:
    return store.fetch("proposals", require_code(code), "proposal")


def list_proposals(
    store: Store,
    *,
    status: str | None = None,
    cycle_code: str | None = None,
    pi_code: str | None = None,
    search: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    if status is not None:
        status = require_choice(status, PROPOSAL_STATUSES, "status")
    if pi_code is not None:
        # One typed equality filter per list query; cycle wins when both are
        # given, so refuse the ambiguous combination instead of ignoring one.
        if cycle_code is not None:
            raise ValidationError(
                "filter proposals by cycle or by pi, not both", code="ambiguous_filter"
            )
        equality: tuple[str, object] = ("pi_code", pi_code)
    else:
        equality = ("cycle_code", cycle_code)
    return list_rows(
        store,
        "proposals",
        status=status,
        search=search,
        search_columns=("code", "title"),
        limit=limit,
        offset=offset,
        equality=equality,
    )


def add_co_investigator(
    store: Store, *, actor: str, proposal_code: str, investigator_code: str
) -> Row:
    actor = require_actor(actor)
    proposal_code = require_code(proposal_code, "proposal_code")
    investigator_code = require_code(investigator_code, "investigator_code")
    with store.transaction():
        proposal = store.fetch("proposals", proposal_code, "proposal")
        if proposal["status"] != "draft":
            raise StateError(
                f"proposal {proposal_code} is {proposal['status']}; "
                "co-investigators join only while it is a draft",
                code="proposal_not_draft",
            )
        investigator = store.fetch("investigators", investigator_code, "investigator")
        if investigator_code == proposal["pi_code"]:
            raise ConflictError(
                f"investigator {investigator_code} is already the principal investigator",
                code="co_investigator_is_pi",
            )
        if investigator["status"] != "active":
            raise ConflictError(
                f"investigator {investigator_code} is {investigator['status']}",
                code="investigator_not_active",
            )
        try:
            store.conn.execute(
                "INSERT INTO proposal_co_investigators(proposal_code, investigator_code, "
                "created_at) VALUES (?, ?, ?)",
                (proposal_code, investigator_code, now_text()),
            )
        except sqlite3.IntegrityError as exc:
            raise ConflictError(
                f"investigator {investigator_code} is already a co-investigator "
                f"on {proposal_code}",
                code="co_investigator_exists",
            ) from exc
        store.audit(
            actor,
            "proposal.add_co_investigator",
            "proposal",
            proposal_code,
            {"investigator": investigator_code},
        )
        return {
            "proposal_code": proposal_code,
            "investigator_code": investigator_code,
            "full_name": investigator["full_name"],
            "role": investigator["role"],
        }


def list_co_investigators(store: Store, proposal_code: str) -> tuple[list[Row], int]:
    proposal_code = require_code(proposal_code, "proposal_code")
    store.fetch("proposals", proposal_code, "proposal")
    rows = store.query(
        "SELECT c.proposal_code, c.investigator_code, i.full_name, i.email, i.role, "
        "c.created_at FROM proposal_co_investigators c "
        "JOIN investigators i ON i.code = c.investigator_code "
        "WHERE c.proposal_code = ? ORDER BY c.investigator_code",
        (proposal_code,),
    )
    return rows, len(rows)


def submit_proposal(store: Store, *, actor: str, code: str) -> Row:
    actor = require_actor(actor)
    code = require_code(code)
    with store.transaction():
        proposal = store.fetch("proposals", code, "proposal")
        check_transition(str(proposal["status"]), "submitted", PROPOSAL_TRANSITIONS, "proposal")
        cycle = store.fetch("observing_cycles", str(proposal["cycle_code"]), "cycle")
        if cycle["status"] != "open":
            raise StateError(
                f"cycle {cycle['code']} is {cycle['status']}; proposals submit while it is open",
                code="cycle_not_open",
            )
        if not str(proposal["abstract"]).strip():
            raise ValidationError(
                f"proposal {code} has a blank abstract and cannot be submitted",
                code="abstract_required",
            )
        stamp = now_text()
        store.conn.execute(
            "UPDATE proposals SET status = 'submitted', submitted_at = ?, updated_at = ? "
            "WHERE code = ?",
            (stamp, stamp, code),
        )
        store.audit(actor, "proposal.submit", "proposal", code, {"cycle": cycle["code"]})
        return store.fetch("proposals", code, "proposal")


def withdraw_proposal(store: Store, *, actor: str, code: str) -> Row:
    actor = require_actor(actor)
    code = require_code(code)
    with store.transaction():
        proposal = store.fetch("proposals", code, "proposal")
        check_transition(str(proposal["status"]), "withdrawn", PROPOSAL_TRANSITIONS, "proposal")
        store.conn.execute(
            "UPDATE proposals SET status = 'withdrawn', updated_at = ? WHERE code = ?",
            (now_text(), code),
        )
        store.audit(actor, "proposal.withdraw", "proposal", code, {"from": proposal["status"]})
        return store.fetch("proposals", code, "proposal")


def decide_proposal(store: Store, *, actor: str, code: str, decision: str) -> Row:
    actor = require_actor(actor)
    code = require_code(code)
    decision = require_choice(decision, DECISIONS, "decision")
    with store.transaction():
        proposal = store.fetch("proposals", code, "proposal")
        check_transition(str(proposal["status"]), decision, PROPOSAL_TRANSITIONS, "proposal")
        cycle = store.fetch("observing_cycles", str(proposal["cycle_code"]), "cycle")
        if cycle["status"] != "review":
            raise StateError(
                f"cycle {cycle['code']} is {cycle['status']}; decisions happen in review",
                code="cycle_not_in_review",
            )
        count = store.query_one(
            "SELECT COUNT(*) AS n FROM reviews WHERE proposal_code = ?", (code,)
        )
        reviews = int(count["n"]) if count else 0
        if reviews < int(cycle["min_reviews"]):
            raise ConflictError(
                f"proposal {code} has {reviews} review(s); "
                f"cycle {cycle['code']} requires at least {cycle['min_reviews']}",
                code="insufficient_reviews",
            )
        stamp = now_text()
        store.conn.execute(
            "UPDATE proposals SET status = ?, decided_at = ?, updated_at = ? WHERE code = ?",
            (decision, stamp, stamp, code),
        )
        store.audit(
            actor, "proposal.decide", "proposal", code, {"decision": decision, "reviews": reviews}
        )
        return store.fetch("proposals", code, "proposal")
