"""In-kind contributions under partner agreements.

A contribution (equipment loan, staff time, data processing, …) is
pledged against an active agreement at an exact integer-cent value,
then received, then verified. Verification is segregated: the
verifying actor must differ from ``recorded_by``, so nobody certifies
their own valuation. The contribution date must fall inside the
agreement period.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault.agreements import fetch_agreement
from astrovault.declarations_funding_releases import (
    INKIND_STATUSES,
    INKIND_TRANSITIONS,
)
from astrovault.errors import conflict, state
from astrovault.grants import MAX_TOTAL_CENTS
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.store import Row, Store
from astrovault.validation_dates import parse_date
from astrovault.validation_numbers import (
    parse_exact_bounded,
    parse_money_cents,
)
from astrovault.validation_text import (
    optional_text,
    require_actor_code,
    require_code,
    require_segregated,
    require_text,
)

_insert = inserter("inkind_contributions", "inkind_contribution")


def create_inkind_contribution(
    store: Store,
    *,
    actor: str,
    code: str,
    agreement_code: str,
    description: str,
    contributed_on: str,
    valued: str | int | None = None,
    valued_cents: int | None = None,
    notes: str = "",
) -> Row:
    actor, code = require_actor_code(actor, code)
    agreement_code = require_code(agreement_code, "agreement_code")
    contributed = parse_date(contributed_on, "contributed_on")
    values = rc.coded_values(
        code,
        status="pledged",
        agreement_code=agreement_code,
        description=require_text(description, "description"),
        valued_cents=parse_exact_bounded(
            valued,
            valued_cents,
            parse_money_cents,
            "valued",
            minimum=1,
            maximum=MAX_TOTAL_CENTS,
        ),
        contributed_on=contributed.isoformat(),
        recorded_by=actor,
        notes=optional_text(notes, "notes"),
    )
    with store.transaction():
        agreement = fetch_agreement(store, agreement_code)
        if agreement["status"] != "active":
            raise state(
                "agreement_not_active",
                f"agreement {agreement_code} is {agreement['status']}; "
                "in-kind contributions are pledged only under active agreements",
            )
        if not str(agreement["starts_on"]) <= contributed.isoformat() <= str(agreement["ends_on"]):
            raise conflict(
                "contribution_outside_period",
                f"contributed_on {contributed.isoformat()} is outside agreement "
                f"{agreement_code} period {agreement['starts_on']}..{agreement['ends_on']}",
            )
        return _insert(
            store,
            values,
            actor,
            agreement=agreement_code,
            valued_cents=values["valued_cents"],
        )


get_inkind_contribution, list_inkind_contributions, _set_status = entity_shapes(
    "inkind_contributions",
    "inkind_contribution",
    INKIND_STATUSES,
    INKIND_TRANSITIONS,
    ("code", "description", "notes"),
    filters=(("agreement_code", None),),
    parent=("agreement_code", "partner_agreements", "partner_agreement"),
)


def _inkind_transition(store: Store, actor: str, code: str, target: str, **kwargs: object) -> Row:
    return rc.transition(
        store,
        table="inkind_contributions",
        label="inkind_contribution",
        actor=actor,
        code=code,
        target=target,
        transitions=INKIND_TRANSITIONS,
        noun="contribution",
        **kwargs,  # type: ignore[arg-type]
    )


def receive_inkind_contribution(store: Store, *, actor: str, code: str) -> Row:
    return _inkind_transition(
        store,
        actor,
        code,
        "received",
        values={"received_at": rc.now_text()},
        check=lambda row, _actor: ({}, {"agreement": row["agreement_code"]}),
    )


def verify_inkind_contribution(store: Store, *, actor: str, code: str) -> Row:
    def check(row: Row, deciding: str) -> tuple[dict[str, object], dict[str, object]]:
        require_segregated(
            deciding,
            row["recorded_by"],
            "inkind_segregation",
            f"actor {deciding} recorded contribution {code}; "
            "verification must come from a different actor",
        )
        return {}, {
            "agreement": row["agreement_code"],
            "valued_cents": row["valued_cents"],
            "recorded_by": row["recorded_by"],
        }

    return _inkind_transition(
        store,
        actor,
        code,
        "verified",
        values={"verified_by": actor, "verified_at": rc.now_text()},
        check=check,
    )
