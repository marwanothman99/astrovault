"""Peer review of submitted proposals, with segregation of duties.

Reviews are accepted only while the cycle is in review and the proposal is
submitted or under review. The reviewer must be an active investigator who
is neither the PI nor a co-investigator — a conflict of interest raises
:class:`~astrovault.errors.PermissionDeniedError`. One review per reviewer per
proposal; the first review moves the proposal to ``under_review``.
"""

from __future__ import annotations

import sqlite3

from astrovault.errors import conflict, denied, state
from astrovault.people import require_active_investigator
from astrovault.registry_list import list_child_rows
from astrovault.registry_write import insert_row, update_row
from astrovault.store import Row, Store
from astrovault.tac_panels import segregation_blockers
from astrovault.validation_numbers import require_float
from astrovault.validation_text import optional_text, require_actor_codes, require_choice
from astrovault.vocab_registry import REVIEW_RECOMMENDATIONS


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
    actor, proposal_code, reviewer_code = require_actor_codes(
        actor,
        proposal_code=proposal_code,
        reviewer_code=reviewer_code,
    )
    score = require_float(score, "score", minimum=0.0, maximum=10.0)
    recommendation = require_choice(recommendation, REVIEW_RECOMMENDATIONS, "recommendation")
    comment = optional_text(comment, "comment", max_length=5000)
    with store.transaction():
        proposal = store.fetch("proposals", proposal_code, "proposal")
        if proposal["status"] not in ("submitted", "under_review"):
            raise state(
                "proposal_not_submitted",
                f"proposal {proposal_code} is {proposal['status']}; "
                "only submitted proposals can be reviewed",
            )
        cycle = store.fetch("observing_cycles", str(proposal["cycle_code"]), "cycle")
        if cycle["status"] != "review":
            raise state(
                "cycle_not_in_review",
                f"cycle {cycle['code']} is {cycle['status']}; reviews happen in review",
            )
        require_active_investigator(store, reviewer_code, "reviewer")
        if segregation_blockers(store, proposal=proposal, reviewer_code=reviewer_code):
            raise denied(
                "reviewer_conflict_of_interest",
                f"investigator {reviewer_code} is the principal investigator or a "
                f"co-investigator on {proposal_code} and cannot review it",
            )
        try:
            review_id = insert_row(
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
            raise conflict(
                "review_exists",
                f"investigator {reviewer_code} has already reviewed {proposal_code}",
            ) from exc
        if proposal["status"] == "submitted":
            update_row(store, "proposals", proposal_code, status="under_review")
        store.audit(
            actor,
            "review.add",
            "proposal",
            proposal_code,
            reviewer=reviewer_code,
            score=score,
            recommendation=recommendation,
        )
        row = store.query_one("SELECT * FROM reviews WHERE id = ?", (review_id,))
        assert row is not None  # noqa: S101 - just inserted in this transaction
        return row


def list_reviews(
    store: Store, proposal_code: str, *, limit: int = 100, offset: int = 0
) -> tuple[list[Row], int]:
    return list_child_rows(store, "reviews", proposal_code, page=(limit, offset))
