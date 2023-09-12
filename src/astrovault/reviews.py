"""Peer review of submitted proposals, with segregation of duties.

Reviews are accepted only while the cycle is in review and the proposal is
submitted or under review. The reviewer must be an active investigator who
is neither the PI nor a co-investigator — a conflict of interest raises
:class:`~astrovault.errors.PermissionDeniedError`. One review per reviewer per
proposal; the first review moves the proposal to ``under_review``.
"""

from __future__ import annotations

import sqlite3

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import REVIEW_RECOMMENDATIONS
from astrovault.errors import ConflictError, PermissionDeniedError, StateError
from astrovault.store import Row, Store


def add_review(
    store: Store,
    *,
    actor: str,
    proposal_code: str,
    reviewer_code: str,
    score: float,
    recommendation: str,
    comment: str = "",
) -> Row:
    actor = v.require_actor(actor)
    proposal_code = v.require_code(proposal_code, "proposal_code")
    reviewer_code = v.require_code(reviewer_code, "reviewer_code")
    score = v.require_float(score, "score", minimum=0.0, maximum=10.0)
    recommendation = v.require_choice(recommendation, REVIEW_RECOMMENDATIONS, "recommendation")
    comment = v.optional_text(comment, "comment", max_length=5000)
    with store.transaction():
        proposal = store.fetch("proposals", proposal_code, "proposal")
        if proposal["status"] not in ("submitted", "under_review"):
            raise StateError(
                f"proposal {proposal_code} is {proposal['status']}; "
                "only submitted proposals can be reviewed",
                code="proposal_not_submitted",
            )
        cycle = store.fetch("observing_cycles", str(proposal["cycle_code"]), "cycle")
        if cycle["status"] != "review":
            raise StateError(
                f"cycle {cycle['code']} is {cycle['status']}; reviews happen in review",
                code="cycle_not_in_review",
            )
        reviewer = store.fetch("investigators", reviewer_code, "investigator")
        if reviewer["status"] != "active":
            raise ConflictError(
                f"reviewer {reviewer_code} is {reviewer['status']}", code="reviewer_not_active"
            )
        if reviewer_code == proposal["pi_code"]:
            raise PermissionDeniedError(
                f"investigator {reviewer_code} is the principal investigator of "
                f"{proposal_code} and cannot review it",
                code="reviewer_conflict_of_interest",
            )
        co = store.query_one(
            "SELECT investigator_code FROM proposal_co_investigators "
            "WHERE proposal_code = ? AND investigator_code = ?",
            (proposal_code, reviewer_code),
        )
        if co is not None:
            raise PermissionDeniedError(
                f"investigator {reviewer_code} is a co-investigator on "
                f"{proposal_code} and cannot review it",
                code="reviewer_conflict_of_interest",
            )
        try:
            review_id = rc.insert_row(
                store,
                "reviews",
                {
                    "proposal_code": proposal_code,
                    "reviewer_code": reviewer_code,
                    "score": score,
                    "recommendation": recommendation,
                    "comment": comment,
                },
                stamp_updated=False,
            )
        except sqlite3.IntegrityError as exc:
            raise ConflictError(
                f"investigator {reviewer_code} has already reviewed {proposal_code}",
                code="review_exists",
            ) from exc
        if proposal["status"] == "submitted":
            store.conn.execute(
                "UPDATE proposals SET status = 'under_review', updated_at = ? WHERE code = ?",
                (rc.now_text(), proposal_code),
            )
        store.audit(
            actor,
            "review.add",
            "proposal",
            proposal_code,
            {"reviewer": reviewer_code, "score": score, "recommendation": recommendation},
        )
        row = store.query_one("SELECT * FROM reviews WHERE id = ?", (review_id,))
        assert row is not None  # noqa: S101 - just inserted in this transaction
        return row


def list_reviews(
    store: Store, proposal_code: str, *, limit: int = 100, offset: int = 0
) -> tuple[list[Row], int]:
    proposal_code = v.require_code(proposal_code, "proposal_code")
    store.fetch("proposals", proposal_code, "proposal")
    limit, offset = rc.page_bounds(limit, offset)
    count = store.query_one(
        "SELECT COUNT(*) AS n FROM reviews WHERE proposal_code = ?", (proposal_code,)
    )
    rows = store.query(
        "SELECT * FROM reviews WHERE proposal_code = ? ORDER BY id LIMIT ? OFFSET ?",
        (proposal_code, limit, offset),
    )
    return rows, int(count["n"]) if count else 0
