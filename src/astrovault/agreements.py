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

from astrovault import validation_dates as vd
from astrovault import validation_text as vt
from astrovault import vocab_funding_releases as vf
from astrovault.errors import state
from astrovault.registry_list import Page
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.registry_write import coded_values
from astrovault.store import Row, Store
from astrovault.validation_numbers import require_int

MAX_GUARANTEED_MINUTES = 100_000 * 60

_insert = inserter("partner_agreements", "partner_agreement")


def enrich_agreement(row: Row, as_of: date | None = None) -> Row:
    enriched = vd.derive_effective_status(
        row,
        flag="is_expired",
        derived_status="expired",
        date_field="ends_on",
        open_statuses=("active",),
        as_of=as_of,
    )
    moment = as_of or vd.utc_now().date()
    ends = vd.parse_date(str(row["ends_on"]), "ends_on")
    enriched["days_until_expiry"] = (ends - moment).days if not enriched["is_expired"] else 0
    enriched["days_expired"] = (moment - ends).days if enriched["is_expired"] else 0
    return enriched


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
    actor, code = vt.require_actor_code(actor, code)
    institution_code = vt.require_code(institution_code, "institution_code")
    starts, ends = vd.parse_date_window(starts_on, ends_on)
    values = coded_values(
        code,
        status="draft",
        institution_code=institution_code,
        kind=vt.require_choice(kind, vf.AGREEMENT_KINDS, "kind"),
        starts_on=starts.isoformat(),
        ends_on=ends.isoformat(),
        guaranteed_minutes_per_cycle=require_int(
            guaranteed_minutes_per_cycle,
            "guaranteed_minutes_per_cycle",
            minimum=0,
            maximum=MAX_GUARANTEED_MINUTES,
        ),
        credit_terms=vt.optional_text(credit_terms, "credit_terms"),
        notes=vt.optional_text(notes, "notes"),
    )
    with store.transaction():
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
        return enrich_agreement(row)


_get, _list, _set_status = entity_shapes(
    "partner_agreements",
    "partner_agreement",
    vf.AGREEMENT_STATUSES,
    vf.AGREEMENT_TRANSITIONS,
    ("code", "credit_terms", "notes"),
    filters=(
        ("institution_code", None),
        ("kind", vf.AGREEMENT_KINDS),
    ),
    parent=("institution_code", "institutions", "institution"),
)


def get_agreement(store: Store, code: str, *, as_of: str | None = None) -> Row:
    return enrich_agreement(_get(store, code), vd.parse_as_of_date(as_of))


def list_agreements(
    store: Store, page: Page | None = None, *, as_of: str | None = None, **given: object
) -> tuple[list[Row], int]:
    moment = vd.parse_as_of_date(as_of)
    rows, total = _list(store, page, **given)
    return [enrich_agreement(row, moment) for row in rows], total


def set_agreement_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    row = _set_status(store, actor=actor, code=code, status=status)
    return enrich_agreement(row)


def fetch_agreement(store: Store, code: str) -> Row:
    return store.fetch("partner_agreements", code, "partner_agreement")


def compliance_report(
    store: Store, code: str, *, cycle_code: str | None = None, as_of: str | None = None
) -> Row:
    """Guaranteed vs awarded minutes per cycle for the partner institution."""
    agreement = enrich_agreement(
        fetch_agreement(store, vt.require_code(code)), vd.parse_as_of_date(as_of)
    )
    cycle_code = vt.optional_code(cycle_code, "cycle_code")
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
        "inkind": inkind_totals(store, str(agreement["code"])),
    }


# Pledged/received/verified in-kind aggregates, inlined as literal
# SQL at both call sites below so no query is assembled from
# fragments: COALESCE(SUM(CASE WHEN status = 'pledged' THEN
# valued_cents END), 0) AS pledged_cents, and likewise received and
# verified.


def inkind_totals(store: Store, agreement_code: str) -> Row:
    """Pledged/received/verified in-kind cents for one agreement."""
    row = store.query_one(
        "SELECT COALESCE(SUM(CASE WHEN status = 'pledged' "
        "THEN valued_cents END), 0) AS pledged_cents, "
        "COALESCE(SUM(CASE WHEN status = 'received' "
        "THEN valued_cents END), 0) AS received_cents, "
        "COALESCE(SUM(CASE WHEN status = 'verified' "
        "THEN valued_cents END), 0) AS verified_cents, "
        "COUNT(*) AS contribution_count "
        "FROM inkind_contributions WHERE agreement_code = ?",
        (agreement_code,),
    )
    assert row is not None  # noqa: S101 - aggregate always returns one row
    return row


def _awarded_minutes_by_institution(store: Store) -> dict[str, int]:
    """Awarded allocation minutes per PI institution, all cycles."""
    rows = store.query(
        "SELECT i.institution_code AS institution_code, "
        "SUM(al.allocated_minutes) AS allocated_minutes "
        "FROM allocations al JOIN proposals p ON p.code = al.proposal_code "
        "JOIN investigators i ON i.code = p.pi_code "
        "WHERE al.status = 'awarded' GROUP BY i.institution_code"
    )
    return {str(row["institution_code"]): int(row["allocated_minutes"]) for row in rows}


def _attach_awarded(rows: list[Row], awarded: dict[str, int]) -> None:
    for row in rows:
        row["allocated_minutes_total"] = awarded.get(str(row["institution_code"]), 0)


def agreement_summary(store: Store, *, as_of: str | None = None) -> Row:
    """Every agreement with its guarantee, awards, and in-kind totals.

    One grouped query joins each agreement to its institution's
    awarded minutes across all cycles and to its in-kind valuation by
    status; ``effective_status`` derives expiry against ``as_of``.
    ``shortfall_cycles`` is not computed here — per-cycle compliance
    is :func:`compliance_report` — this is the portfolio glance.
    """
    moment = vd.parse_as_of_date(as_of)
    rows = store.query(
        "SELECT a.*, "
        "COALESCE(ik.pledged_cents, 0) AS inkind_pledged_cents, "
        "COALESCE(ik.received_cents, 0) AS inkind_received_cents, "
        "COALESCE(ik.verified_cents, 0) AS inkind_verified_cents "
        "FROM partner_agreements a "
        "LEFT JOIN (SELECT agreement_code, "
        "COALESCE(SUM(CASE WHEN status = 'pledged' "
        "THEN valued_cents END), 0) AS pledged_cents, "
        "COALESCE(SUM(CASE WHEN status = 'received' "
        "THEN valued_cents END), 0) AS received_cents, "
        "COALESCE(SUM(CASE WHEN status = 'verified' "
        "THEN valued_cents END), 0) AS verified_cents "
        "FROM inkind_contributions GROUP BY agreement_code) ik "
        "ON ik.agreement_code = a.code "
        "ORDER BY a.institution_code, a.code"
    )
    _attach_awarded(rows, _awarded_minutes_by_institution(store))
    agreements = [enrich_agreement(row, moment) for row in rows]
    return {
        "as_of": moment.isoformat(),
        "agreement_count": len(agreements),
        "active_count": sum(1 for row in agreements if row["effective_status"] == "active"),
        "expired_count": sum(1 for row in agreements if row["effective_status"] == "expired"),
        "guaranteed_minutes_per_cycle_total": sum(
            int(row["guaranteed_minutes_per_cycle"])
            for row in agreements
            if row["effective_status"] == "active"
        ),
        "inkind_verified_cents": sum(int(row["inkind_verified_cents"]) for row in agreements),
        "agreements": agreements,
    }


def expiring_agreements(store: Store, *, as_of: str | None = None, within_days: int = 90) -> Row:
    """Active agreements ending within ``within_days`` of ``as_of``.

    The renewal watch-list: stored-active agreements whose inclusive
    end date falls in ``[as_of, as_of + within_days]``, soonest first,
    each enriched with ``days_until_expiry`` and its institution's
    awarded minutes so a renewal conversation starts from what the
    partner actually received. Already-expired agreements are not
    listed — they are visible in the summary — and draft or
    terminated agreements never appear. ``expiring_count`` drives the
    CLI exit code so monitoring notices a guarantee about to lapse.
    """
    from datetime import timedelta

    moment = vd.parse_as_of_date(as_of)
    within_days = require_int(within_days, "within_days", minimum=0, maximum=3650)
    horizon = moment + timedelta(days=within_days)
    rows = store.query(
        "SELECT a.* FROM partner_agreements a "
        "WHERE a.status = 'active' AND a.ends_on >= ? AND a.ends_on <= ? "
        "ORDER BY a.ends_on, a.code",
        (moment.isoformat(), horizon.isoformat()),
    )
    _attach_awarded(rows, _awarded_minutes_by_institution(store))
    agreements = [enrich_agreement(row, moment) for row in rows]
    return {
        "as_of": moment.isoformat(),
        "within_days": within_days,
        "horizon_on": horizon.isoformat(),
        "expiring_count": len(agreements),
        "guaranteed_minutes_at_risk": sum(
            int(row["guaranteed_minutes_per_cycle"]) for row in agreements
        ),
        "agreements": agreements,
    }
