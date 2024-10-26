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

from astrovault import registry_common as rc
from astrovault import tac_panels
from astrovault import validation as v
from astrovault.declarations import RECOMMENDATION_STATUSES
from astrovault.errors import ConflictError, StateError
from astrovault.store import Row, Store

MAX_RECOMMENDED_MINUTES = 100_000 * 60


def quorum_required(member_count: int) -> int:
    """At least half the panel, rounded up (a panel of one needs one)."""
    return (member_count + 1) // 2


def _validate_minutes_rank(proposal: Row, recommended_minutes: int, rank: int) -> tuple[int, int]:
    minutes = v.require_int(
        recommended_minutes, "recommended_minutes", minimum=0, maximum=MAX_RECOMMENDED_MINUTES
    )
    if minutes > int(proposal["requested_minutes"]):
        raise ConflictError(
            f"recommended {minutes} minutes exceeds requested "
            f"{proposal['requested_minutes']} minutes for {proposal['code']}",
            code="recommendation_exceeds_requested",
        )
    return minutes, v.require_int(rank, "rank", minimum=1, maximum=10_000)


def _check_scope(panel: Row, proposal: Row) -> None:
    if not tac_panels.proposal_in_panel_scope(panel, proposal):
        raise ConflictError(
            f"proposal {proposal['code']} is outside panel {panel['code']} scope",
            code="proposal_outside_panel_scope",
        )


def _fetch(store: Store, recommendation_id: int) -> Row:
    return rc.fetch_by_id(store, "panel_recommendations", recommendation_id, "recommendation")


def create_recommendation(
    store: Store,
    *,
    actor: str,
    panel_code: str,
    proposal_code: str,
    recommended_minutes: int,
    rank: int,
    rationale: str,
) -> Row:
    actor = v.require_actor(actor)
    panel_code = v.require_code(panel_code, "panel_code")
    proposal_code = v.require_code(proposal_code, "proposal_code")
    rationale = v.require_text(rationale, "rationale", max_length=5000)
    with store.transaction():
        panel = tac_panels.require_active_panel(store, panel_code)
        proposal = store.fetch("proposals", proposal_code, "proposal")
        _check_scope(panel, proposal)
        minutes, rank = _validate_minutes_rank(proposal, recommended_minutes, rank)
        try:
            recommendation_id = rc.insert_row(
                store,
                "panel_recommendations",
                {
                    "panel_code": panel_code,
                    "proposal_code": proposal_code,
                    "recommended_minutes": minutes,
                    "rank": rank,
                    "rationale": rationale,
                    "status": "draft",
                },
            )
        except sqlite3.IntegrityError as exc:
            raise ConflictError(
                f"panel {panel_code} already has a recommendation for "
                f"{proposal_code} or at rank {rank}; ranks are unique per panel",
                code="recommendation_conflict",
            ) from exc
        store.audit(
            actor,
            "recommendation.create",
            "panel",
            panel_code,
            {"recommendation": recommendation_id, "proposal": proposal_code, "rank": rank},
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
    actor = v.require_actor(actor)
    recommendation_id = v.require_int(
        recommendation_id, "recommendation_id", minimum=1, maximum=10**12
    )
    with store.transaction():
        row = _fetch(store, recommendation_id)
        if row["status"] != "draft":
            raise StateError(
                f"recommendation {recommendation_id} is final and immutable",
                code="recommendation_final",
            )
        tac_panels.require_active_panel(store, str(row["panel_code"]))
        proposal = store.fetch("proposals", str(row["proposal_code"]), "proposal")
        minutes, new_rank = _validate_minutes_rank(
            proposal,
            int(row["recommended_minutes"]) if recommended_minutes is None else recommended_minutes,
            int(row["rank"]) if rank is None else rank,
        )
        values: dict[str, object] = {"recommended_minutes": minutes, "rank": new_rank}
        if rationale is not None:
            values["rationale"] = v.require_text(rationale, "rationale", max_length=5000)
        try:
            rc.update_row(store, "panel_recommendations", recommendation_id, values)
        except sqlite3.IntegrityError as exc:
            raise ConflictError(
                f"panel {row['panel_code']} already uses rank {new_rank}; "
                "ranks are unique per panel",
                code="recommendation_conflict",
            ) from exc
        store.audit(
            actor,
            "recommendation.update",
            "panel",
            str(row["panel_code"]),
            {"recommendation": recommendation_id, "rank": new_rank, "minutes": minutes},
        )
        return _fetch(store, recommendation_id)


def finalise_recommendation(store: Store, *, actor: str, recommendation_id: int) -> Row:
    actor = v.require_actor(actor)
    recommendation_id = v.require_int(
        recommendation_id, "recommendation_id", minimum=1, maximum=10**12
    )
    with store.transaction():
        row = _fetch(store, recommendation_id)
        if row["status"] != "draft":
            raise StateError(
                f"recommendation {recommendation_id} is already final",
                code="already_in_state",
            )
        tac_panels.require_active_panel(store, str(row["panel_code"]))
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
            raise ConflictError(
                f"panel {row['panel_code']} quorum is {quorum} of {len(members)} "
                f"members with a review of {row['proposal_code']}; only "
                f"{reviewers} have reviewed it",
                code="recommendation_quorum_not_met",
            )
        rc.update_row(
            store,
            "panel_recommendations",
            recommendation_id,
            {"status": "final", "finalised_by": actor, "finalised_at": rc.now_text()},
        )
        store.audit(
            actor,
            "recommendation.finalise",
            "panel",
            str(row["panel_code"]),
            {"recommendation": recommendation_id, "reviewers": reviewers, "quorum": quorum},
        )
        return _fetch(store, recommendation_id)


def get_recommendation(store: Store, recommendation_id: int) -> Row:
    recommendation_id = v.require_int(
        recommendation_id, "recommendation_id", minimum=1, maximum=10**12
    )
    return _fetch(store, recommendation_id)


def list_recommendations(
    store: Store,
    *,
    panel_code: str | None = None,
    proposal_code: str | None = None,
    status: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    return rc.paged_table(
        store,
        "panel_recommendations",
        equals={
            "panel_code": v.optional_code(panel_code, "panel_code"),
            "proposal_code": v.optional_code(proposal_code, "proposal_code"),
            "status": v.optional_choice(status, RECOMMENDATION_STATUSES, "status"),
        },
        order_by="panel_code, rank",
        limit=limit,
        offset=offset,
    )


def final_recommendation(store: Store, *, panel_code: str, proposal_code: str) -> Row:
    """The panel's final recommendation for a proposal, or a typed refusal."""
    row = store.query_one(
        "SELECT * FROM panel_recommendations WHERE panel_code = ? AND proposal_code = ?",
        (panel_code, proposal_code),
    )
    if row is None:
        raise ConflictError(
            f"panel {panel_code} has no recommendation for {proposal_code}",
            code="recommendation_missing",
        )
    if row["status"] != "final":
        raise StateError(
            f"panel {panel_code} recommendation for {proposal_code} is still draft",
            code="recommendation_not_final",
        )
    return row
