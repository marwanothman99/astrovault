"""Panel deliberation: ranked recommendations with a review quorum.

A recommendation records what a panel advises for one proposal in its
scope: recommended minutes (never above the requested minutes; zero is
a legitimate "award nothing"), a rank unique within the panel, and a
rationale. Drafts may be revised; finalising requires a quorum — at
least half the current panel members, rounded up, have a review on
record for the proposal — and final recommendations are immutable.
A proposal decision may consume a final recommendation (see
``proposals.decide_proposal``), surfacing its recommended minutes as
the allocation suggestion without changing the decision rules.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager

from astrovault import registry_common as rc
from astrovault import tac_panels
from astrovault.declarations_coordination import RECOMMENDATION_STATUSES
from astrovault.errors import conflict, state
from astrovault.registry_shapes import child_lister
from astrovault.store import Row, Store
from astrovault.validation_numbers import (
    require_actor_id,
    require_id,
    require_int,
)
from astrovault.validation_text import (
    require_actor_codes,
    require_text,
)

MAX_RECOMMENDED_MINUTES = 100_000 * 60


def quorum_required(member_count: int) -> int:
    """At least half the panel, rounded up (a panel of one needs one)."""
    return (member_count + 1) // 2


def _validate_minutes_rank(proposal: Row, recommended_minutes: int, rank: int) -> tuple[int, int]:
    minutes = require_int(
        recommended_minutes, "recommended_minutes", minimum=0, maximum=MAX_RECOMMENDED_MINUTES
    )
    if minutes > int(proposal["requested_minutes"]):
        raise conflict(
            "recommendation_exceeds_requested",
            f"recommended {minutes} minutes exceeds requested "
            f"{proposal['requested_minutes']} minutes for {proposal['code']}",
        )
    return minutes, require_int(rank, "rank", minimum=1, maximum=10_000)


def _check_scope(panel: Row, proposal: Row) -> None:
    if not tac_panels.proposal_in_panel_scope(panel, proposal):
        raise conflict(
            "proposal_outside_panel_scope",
            f"proposal {proposal['code']} is outside panel {panel['code']} scope",
        )


def _fetch(store: Store, recommendation_id: int) -> Row:
    return rc.fetch_by_id(store, "panel_recommendations", recommendation_id, "recommendation")


def _draft_or_refuse(store: Store, recommendation_id: int, message: str, code: str) -> Row:
    row = _fetch(store, recommendation_id)
    if row["status"] != "draft":
        raise state(code, message)
    tac_panels.require_active_panel(store, str(row["panel_code"]))
    return row


@contextmanager
def _draft_transaction(
    store: Store, actor: str, recommendation_id: int, message: str, code: str
) -> Iterator[tuple[str, int, Row]]:
    """Validate actor/id, then yield the draft row inside a transaction."""
    actor, recommendation_id = require_actor_id(actor, recommendation_id, "recommendation_id")
    with store.transaction():
        yield actor, recommendation_id, _draft_or_refuse(store, recommendation_id, message, code)


def create_recommendation(
    store: Store,
    *,
    actor: str,
    code: str,
    proposal_code: str,
    recommended_minutes: int,
    rank: int,
    rationale: str,
) -> Row:
    actor, code, proposal_code = require_actor_codes(actor, code=code, proposal_code=proposal_code)
    rationale = require_text(rationale, "rationale", max_length=5000)
    with store.transaction():
        panel = tac_panels.require_active_panel(store, code)
        proposal = store.fetch("proposals", proposal_code, "proposal")
        _check_scope(panel, proposal)
        minutes, rank = _validate_minutes_rank(proposal, recommended_minutes, rank)
        try:
            recommendation_id = rc.insert_row(
                store,
                "panel_recommendations",
                {
                    "panel_code": code,
                    "proposal_code": proposal_code,
                    "recommended_minutes": minutes,
                    "rank": rank,
                    "rationale": rationale,
                    "status": "draft",
                },
            )
        except sqlite3.IntegrityError as exc:
            raise conflict(
                "recommendation_conflict",
                f"panel {code} already has a recommendation for "
                f"{proposal_code} or at rank {rank}; ranks are unique per panel",
            ) from exc
        store.audit(
            actor,
            "recommendation.create",
            "panel",
            code,
            recommendation=recommendation_id,
            proposal=proposal_code,
            rank=rank,
        )
        return _fetch(store, recommendation_id)


def update_recommendation(
    store: Store,
    *,
    actor: str,
    recommendation_id: int,
    recommended_minutes: int | None = None,
    rank: int | None = None,
    rationale: str | None = None,
) -> Row:
    message = f"recommendation {recommendation_id} is final and immutable"
    with _draft_transaction(store, actor, recommendation_id, message, "recommendation_final") as (
        actor,
        recommendation_id,
        row,
    ):
        proposal = store.fetch("proposals", str(row["proposal_code"]), "proposal")
        minutes, new_rank = _validate_minutes_rank(
            proposal,
            int(row["recommended_minutes"]) if recommended_minutes is None else recommended_minutes,
            int(row["rank"]) if rank is None else rank,
        )
        values: dict[str, object] = {"recommended_minutes": minutes, "rank": new_rank}
        if rationale is not None:
            values["rationale"] = require_text(rationale, "rationale", max_length=5000)
        try:
            rc.update_row(store, "panel_recommendations", recommendation_id, values)
        except sqlite3.IntegrityError as exc:
            raise conflict(
                "recommendation_conflict",
                f"panel {row['panel_code']} already uses rank {new_rank}; "
                "ranks are unique per panel",
            ) from exc
        store.audit(
            actor,
            "recommendation.update",
            "panel",
            str(row["panel_code"]),
            recommendation=recommendation_id,
            rank=new_rank,
            minutes=minutes,
        )
        return _fetch(store, recommendation_id)


def finalise_recommendation(store: Store, *, actor: str, recommendation_id: int) -> Row:
    message = f"recommendation {recommendation_id} is already final"
    with _draft_transaction(store, actor, recommendation_id, message, "already_in_state") as (
        actor,
        recommendation_id,
        row,
    ):
        proposal = store.fetch("proposals", str(row["proposal_code"]), "proposal")
        _validate_minutes_rank(proposal, int(row["recommended_minutes"]), int(row["rank"]))
        members = tac_panels.panel_member_codes(store, str(row["panel_code"]))
        reviewed = store.query_one(
            "SELECT COUNT(DISTINCT r.reviewer_code) AS n FROM reviews r "
            "JOIN panel_members m ON m.investigator_code = r.reviewer_code "
            "WHERE m.panel_code = ? AND r.proposal_code = ?",
            (row["panel_code"], row["proposal_code"]),
        )
        reviewers = int(reviewed["n"]) if reviewed else 0
        quorum = quorum_required(len(members))
        if reviewers < quorum:
            raise conflict(
                "recommendation_quorum_not_met",
                f"panel {row['panel_code']} quorum is {quorum} of {len(members)} "
                f"members with a review of {row['proposal_code']}; only "
                f"{reviewers} have reviewed it",
            )
        rc.update_row(
            store,
            "panel_recommendations",
            recommendation_id,
            status="final",
            finalised_by=actor,
            finalised_at=rc.now_text(),
        )
        store.audit(
            actor,
            "recommendation.finalise",
            "panel",
            str(row["panel_code"]),
            recommendation=recommendation_id,
            reviewers=reviewers,
            quorum=quorum,
        )
        return _fetch(store, recommendation_id)


def get_recommendation(store: Store, recommendation_id: int) -> Row:
    recommendation_id = require_id(recommendation_id, "recommendation_id")
    return _fetch(store, recommendation_id)


list_recommendations = child_lister(
    "panel_recommendations",
    "panel_code, rank",
    (("panel_code", None), ("proposal_code", None), ("status", RECOMMENDATION_STATUSES)),
)


def final_recommendation(store: Store, *, panel_code: str, proposal_code: str) -> Row:
    """The panel's final recommendation for a proposal, or a typed refusal."""
    row = store.query_one(
        "SELECT * FROM panel_recommendations WHERE panel_code = ? AND proposal_code = ?",
        (panel_code, proposal_code),
    )
    if row is None:
        raise conflict(
            "recommendation_missing",
            f"panel {panel_code} has no recommendation for {proposal_code}",
        )
    if row["status"] != "final":
        raise state(
            "recommendation_not_final",
            f"panel {panel_code} recommendation for {proposal_code} is still draft",
        )
    return row
