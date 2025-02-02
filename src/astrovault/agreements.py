"""Partner agreements and guaranteed-time compliance.

An agreement with a partner institution (memorandum of understanding,
data-sharing, facility-access, or joint-program) runs over an
inclusive date period and may guarantee telescope minutes per
observing cycle, with optional free-text credit terms. ``expired``
is stored only by an explicit status change; reads derive
``effective_status``/``is_expired`` against a date (default today,
UTC) so an active agreement past its end date reports expired
without a background sweeper, exactly like derived invoice overdue.

Compliance compares the guarantee against what the institution was
actually awarded: awarded allocation minutes joined through proposals
to their PI's institution, grouped by observing cycle. Declined and
expired allocations do not count. The report covers every cycle with
awards for the institution (or one named cycle, reported even at
zero), with the shortfall in exact minutes; ``compliant`` is false —
and the CLI exits 1 — while any covered cycle falls short.
"""

from __future__ import annotations

from datetime import date

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import AGREEMENT_KINDS, AGREEMENT_STATUSES, AGREEMENT_TRANSITIONS
from astrovault.errors import state
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.store import Row, Store

MAX_GUARANTEED_MINUTES = 100_000 * 60

_insert = inserter("partner_agreements", "partner_agreement")


def parse_as_of(as_of: str | None) -> date:
    return v.parse_date(as_of, "as_of") if as_of else v.utc_now().date()


def enrich_agreement(row: Row, as_of: date) -> Row:
    expired = row["status"] == "active" and str(row["ends_on"]) < as_of.isoformat()
    row["is_expired"] = expired
    row["effective_status"] = "expired" if expired else row["status"]
    row["expired_as_of"] = as_of.isoformat()
    return row


def create_agreement(
    store: Store,
    *,
    actor: str,
    code: str,
    institution_code: str,
    kind: str,
    starts_on: str,
    ends_on: str,
    guaranteed_minutes_per_cycle: int = 0,
    credit_terms: str = "",
    notes: str = "",
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    institution_code = v.require_code(institution_code, "institution_code")
    starts, ends = v.parse_date_window(starts_on, ends_on)
    values = rc.coded_values(
        code,
        "draft",
        institution_code=institution_code,
        kind=v.require_choice(kind, AGREEMENT_KINDS, "kind"),
        starts_on=starts.isoformat(),
        ends_on=ends.isoformat(),
        guaranteed_minutes_per_cycle=v.require_int(
            guaranteed_minutes_per_cycle,
            "guaranteed_minutes_per_cycle",
            minimum=0,
            maximum=MAX_GUARANTEED_MINUTES,
        ),
        credit_terms=v.optional_text(credit_terms, "credit_terms"),
        notes=v.optional_text(notes, "notes"),
    )
    with store.transaction():
        rc.ensure_absent(store, "partner_agreements", code, "partner_agreement")
        institution = store.fetch("institutions", institution_code, "institution")
        if institution["status"] == "closed":
            raise state(
                "institution_closed",
                f"institution {institution_code} is closed; it takes no new agreements",
            )
        row = _insert(
            store,
            values,
            actor,
            institution=institution_code,
            kind=values["kind"],
            guaranteed_minutes_per_cycle=values["guaranteed_minutes_per_cycle"],
        )
        return enrich_agreement(row, parse_as_of(None))


_get, _list, _set_status = entity_shapes(
    "partner_agreements",
    "partner_agreement",
    AGREEMENT_STATUSES,
    AGREEMENT_TRANSITIONS,
    ("code", "credit_terms", "notes"),
    filters=(
        ("institution_code", None),
        ("kind", AGREEMENT_KINDS),
    ),
    parent=("institution_code", "institutions", "institution"),
)


def get_agreement(store: Store, code: str, *, as_of: str | None = None) -> Row:
    return enrich_agreement(_get(store, code), parse_as_of(as_of))


def list_agreements(
    store: Store, page: rc.Page | None = None, *, as_of: str | None = None, **given: object
) -> tuple[list[Row], int]:
    moment = parse_as_of(as_of)
    rows, total = _list(store, page, **given)
    return [enrich_agreement(row, moment) for row in rows], total


def set_agreement_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    row = _set_status(store, actor=actor, code=code, status=status)
    return enrich_agreement(row, parse_as_of(None))


def fetch_agreement(store: Store, code: str) -> Row:
    return store.fetch("partner_agreements", code, "partner_agreement")


def compliance_report(
    store: Store, code: str, *, cycle_code: str | None = None, as_of: str | None = None
) -> Row:
    """Guaranteed vs awarded minutes per cycle for the partner institution."""
    agreement = enrich_agreement(fetch_agreement(store, v.require_code(code)), parse_as_of(as_of))
    cycle_code = v.optional_code(cycle_code, "cycle_code")
    if cycle_code is not None:
        store.fetch("observing_cycles", cycle_code, "cycle")
    rows = store.query(
        "SELECT p.cycle_code AS cycle_code, "
        "SUM(a.allocated_minutes) AS allocated_minutes, COUNT(*) AS allocation_count "
        "FROM allocations a JOIN proposals p ON p.code = a.proposal_code "
        "JOIN investigators i ON i.code = p.pi_code "
        "WHERE a.status = 'awarded' AND i.institution_code = :institution "
        "AND (:cycle IS NULL OR p.cycle_code = :cycle) "
        "GROUP BY p.cycle_code ORDER BY p.cycle_code",
        {"cycle": cycle_code, "institution": agreement["institution_code"]},
    )
    guaranteed = int(agreement["guaranteed_minutes_per_cycle"])
    cycles: list[Row] = [
        {
            "cycle_code": row["cycle_code"],
            "guaranteed_minutes": guaranteed,
            "allocated_minutes": int(row["allocated_minutes"]),
            "allocation_count": int(row["allocation_count"]),
            "shortfall_minutes": max(guaranteed - int(row["allocated_minutes"]), 0),
        }
        for row in rows
    ]
    if cycle_code is not None and not cycles:
        cycles = [
            {
                "cycle_code": cycle_code,
                "guaranteed_minutes": guaranteed,
                "allocated_minutes": 0,
                "allocation_count": 0,
                "shortfall_minutes": guaranteed,
            }
        ]
    for entry in cycles:
        entry["compliant"] = entry["shortfall_minutes"] == 0
    return {
        "agreement_code": agreement["code"],
        "institution_code": agreement["institution_code"],
        "kind": agreement["kind"],
        "status": agreement["status"],
        "effective_status": agreement["effective_status"],
        "guaranteed_minutes_per_cycle": guaranteed,
        "cycles": cycles,
        "shortfall_minutes": sum(int(entry["shortfall_minutes"]) for entry in cycles),
        "compliant": all(entry["compliant"] for entry in cycles),
    }
