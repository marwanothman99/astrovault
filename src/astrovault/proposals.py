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
- A decision may consume a panel's final recommendation
  (``panel_code``): its recommended minutes become the allocation
  suggestion on an acceptance; the decision rules do not change.
- Every proposal carries an observing-constraint profile (see
  ``constraints.py``), defaulted at creation and revisable while live.
"""

from __future__ import annotations

import sqlite3

from astrovault import constraints as constraint_profiles
from astrovault import registry_common as rc
from astrovault.declarations_registry import (
    PROPOSAL_STATUSES,
    PROPOSAL_TRANSITIONS,
    SCIENCE_CATEGORIES,
)
from astrovault.errors import conflict, refuse, state
from astrovault.notification_events import notification_detail, notify_proposal_decided
from astrovault.people import require_active_pi
from astrovault.registry_shapes import getter
from astrovault.store import Row, Store
from astrovault.validation_numbers import (
    parse_hours_to_minutes,
    require_int,
    resolve_exact_unit,
)
from astrovault.validation_text import (
    optional_code,
    optional_text,
    require_actor_code,
    require_actor_codes,
    require_choice,
    require_code,
    require_codes,
    require_text,
)

MAX_REQUESTED_MINUTES = 100_000 * 60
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
    requested_hours: str | int | None = None,
    requested_minutes: int | None = None,
    abstract: str = "",
    program_code: str | None = None,
    max_airmass: str | int | None = None,
    max_airmass_tenths: int | None = None,
    twilight_level: str | None = None,
    min_altitude_deg: str | int | None = None,
    min_altitude_tenths: int | None = None,
    max_moon_illumination_percent: int | None = None,
    min_moon_separation_deg: str | int | None = None,
    min_moon_separation_tenths: int | None = None,
) -> Row:
    actor, code = require_actor_code(actor, code)
    cycle_code, pi_code = require_codes(cycle_code=cycle_code, pi_code=pi_code)
    program_code = optional_code(program_code, "program_code")
    minutes = require_int(
        resolve_exact_unit(
            requested_hours, requested_minutes, parse_hours_to_minutes, "requested_hours"
        ),
        "requested_minutes",
        minimum=1,
        maximum=MAX_REQUESTED_MINUTES,
    )
    values = rc.coded_values(
        code,
        status="draft",
        cycle_code=cycle_code,
        pi_code=pi_code,
        title=require_text(title, "title", max_length=300),
        abstract=optional_text(abstract, "abstract", max_length=10_000),
        science_category=require_choice(science_category, SCIENCE_CATEGORIES, "science_category"),
        requested_minutes=minutes,
        program_code=program_code,
        **constraint_profiles.resolve_constraint_columns(
            min_altitude_deg=min_altitude_deg,
            min_altitude_tenths=min_altitude_tenths,
            max_airmass=max_airmass,
            max_airmass_tenths=max_airmass_tenths,
            max_moon_illumination_percent=max_moon_illumination_percent,
            min_moon_separation_deg=min_moon_separation_deg,
            min_moon_separation_tenths=min_moon_separation_tenths,
            twilight_level=twilight_level,
            with_defaults=True,
        ),
    )
    with store.transaction():
        rc.ensure_absent(store, "proposals", code, "proposal")
        cycle = store.fetch("observing_cycles", cycle_code, "cycle")
        if cycle["status"] == "closed":
            raise state("cycle_closed", f"cycle {cycle_code} is closed")
        require_active_pi(store, pi_code, "a proposal")
        if program_code is not None:
            from astrovault.research_programs import require_linkable_program

            require_linkable_program(store, program_code, pi_code=pi_code)
        if minutes > int(cycle["max_requested_minutes"]):
            raise refuse(
                "exceeds_cycle_cap",
                f"requested {minutes} minutes exceeds cycle cap "
                f"{cycle['max_requested_minutes']} minutes for {cycle_code}",
            )
        rc.insert_row(store, "proposals", values)
        store.audit_action(
            actor, "proposal.create", code, cycle=cycle_code, pi=pi_code, program=program_code
        )
        return constraint_profiles.enrich_proposal(store.fetch("proposals", code, "proposal"))


get_proposal = getter("proposals", "proposal", constraint_profiles.enrich_proposal)


def list_proposals(
    store: Store,
    *,
    cycle_code: str | None = None,
    pi_code: str | None = None,
    page: rc.Page | None = None,
) -> tuple[list[Row], int]:
    if pi_code is not None and cycle_code is not None:
        # One typed equality filter per list query; refuse the ambiguous
        # combination instead of silently ignoring one filter.
        raise refuse("ambiguous_filter", "filter proposals by cycle or by pi, not both")
    equality: tuple[str, object] = (
        ("pi_code", pi_code) if pi_code is not None else ("cycle_code", cycle_code)
    )
    rows, total = rc.list_entities(
        store,
        "proposals",
        statuses=PROPOSAL_STATUSES,
        search_columns=("code", "title"),
        page=page,
        equality=equality,
    )
    return [constraint_profiles.enrich_proposal(row) for row in rows], total


def add_co_investigator(
    store: Store, *, actor: str, proposal_code: str, investigator_code: str
) -> Row:
    actor, proposal_code, investigator_code = require_actor_codes(
        actor,
        proposal_code=proposal_code,
        investigator_code=investigator_code,
    )
    with store.transaction():
        proposal = store.fetch("proposals", proposal_code, "proposal")
        if proposal["status"] != "draft":
            raise state(
                "proposal_not_draft",
                f"proposal {proposal_code} is {proposal['status']}; "
                "co-investigators join only while it is a draft",
            )
        investigator = store.fetch("investigators", investigator_code, "investigator")
        if investigator_code == proposal["pi_code"]:
            raise conflict(
                "co_investigator_is_pi",
                f"investigator {investigator_code} is already the principal investigator",
            )
        if investigator["status"] != "active":
            raise conflict(
                "investigator_not_active",
                f"investigator {investigator_code} is {investigator['status']}",
            )
        try:
            rc.insert_row(
                store,
                "proposal_co_investigators",
                {"proposal_code": proposal_code, "investigator_code": investigator_code},
                stamp_updated=False,
            )
        except sqlite3.IntegrityError as exc:
            raise conflict(
                "co_investigator_exists",
                f"investigator {investigator_code} is already a co-investigator "
                f"on {proposal_code}",
            ) from exc
        store.audit_action(
            actor, "proposal.add_co_investigator", proposal_code, investigator=investigator_code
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
    actor, code = require_actor_code(actor, code)
    with store.transaction():
        proposal = store.fetch("proposals", code, "proposal")
        rc.check_transition(str(proposal["status"]), "submitted", PROPOSAL_TRANSITIONS, "proposal")
        cycle = store.fetch("observing_cycles", str(proposal["cycle_code"]), "cycle")
        if cycle["status"] != "open":
            raise state(
                "cycle_not_open",
                f"cycle {cycle['code']} is {cycle['status']}; proposals submit while it is open",
            )
        if not str(proposal["abstract"]).strip():
            raise refuse(
                "abstract_required", f"proposal {code} has a blank abstract and cannot be submitted"
            )
        rc.update_row(store, "proposals", code, status="submitted", submitted_at=rc.now_text())
        store.audit_action(actor, "proposal.submit", code, cycle=cycle["code"])
        return constraint_profiles.enrich_proposal(store.fetch("proposals", code, "proposal"))


def withdraw_proposal(store: Store, *, actor: str, code: str) -> Row:
    actor, code = require_actor_code(actor, code)
    with store.transaction():
        proposal = store.fetch("proposals", code, "proposal")
        rc.check_transition(str(proposal["status"]), "withdrawn", PROPOSAL_TRANSITIONS, "proposal")
        rc.update_row(store, "proposals", code, status="withdrawn")
        store.audit_action(actor, "proposal.withdraw", code, **{"from": proposal["status"]})
        return constraint_profiles.enrich_proposal(store.fetch("proposals", code, "proposal"))


def decide_proposal(
    store: Store, *, actor: str, code: str, decision: str, panel_code: str | None = None
) -> Row:
    actor, code = require_actor_code(actor, code)
    decision = require_choice(decision, DECISIONS, "decision")
    panel_code = optional_code(panel_code, "panel_code")
    with store.transaction():
        proposal = store.fetch("proposals", code, "proposal")
        rc.check_transition(str(proposal["status"]), decision, PROPOSAL_TRANSITIONS, "proposal")
        cycle = store.fetch("observing_cycles", str(proposal["cycle_code"]), "cycle")
        if cycle["status"] != "review":
            raise state(
                "cycle_not_in_review",
                f"cycle {cycle['code']} is {cycle['status']}; decisions happen in review",
            )
        count = store.query_one(
            "SELECT COUNT(*) AS n FROM reviews WHERE proposal_code = ?", (code,)
        )
        reviews = int(count["n"]) if count else 0
        if reviews < int(cycle["min_reviews"]):
            raise conflict(
                "insufficient_reviews",
                f"proposal {code} has {reviews} review(s); "
                f"cycle {cycle['code']} requires at least {cycle['min_reviews']}",
            )
        recommendation = None
        if panel_code is not None:
            # Consuming a panel recommendation: it must be final, and an
            # acceptance surfaces its minutes as the allocation
            # suggestion. The decision rules above are unchanged.
            from astrovault.panel_recommendations import final_recommendation

            recommendation = final_recommendation(store, panel_code=panel_code, proposal_code=code)
        rc.update_row(store, "proposals", code, status=decision, decided_at=rc.now_text())
        notification = notify_proposal_decided(store, proposal, decision)
        detail: dict[str, object] = {
            "decision": decision,
            "reviews": reviews,
            **notification_detail(notification),
        }
        if recommendation is not None:
            detail.update(
                {
                    "panel": panel_code,
                    "recommendation": recommendation["id"],
                    "recommended_minutes": recommendation["recommended_minutes"],
                    "rank": recommendation["rank"],
                }
            )
        store.audit_action(actor, "proposal.decide", code, detail)
        row = constraint_profiles.enrich_proposal(store.fetch("proposals", code, "proposal"))
        if recommendation is not None:
            row["panel_code"] = panel_code
            row["recommendation_id"] = recommendation["id"]
            row["recommended_minutes"] = recommendation["recommended_minutes"]
            row["recommendation_rank"] = recommendation["rank"]
            row["allocation_suggestion_minutes"] = (
                int(recommendation["recommended_minutes"]) if decision == "accepted" else 0
            )
        return row
