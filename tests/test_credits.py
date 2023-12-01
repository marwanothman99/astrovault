"""Allocation credits: ledger, balance floor, reconciliation."""

import pytest

from astrovault.credits import (
    get_credit_account,
    list_credit_accounts,
    list_credit_transactions,
    open_credit_account,
    post_credit_transaction,
    verify_credits,
)
from astrovault.errors import ConflictError, NotFoundError, ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code


def funded(store: Store, minutes: int = 600) -> None:
    open_credit_account(store, actor=ACTOR, institution_code="astro-inst")
    post_credit_transaction(
        store,
        actor=ACTOR,
        institution_code="astro-inst",
        delta_minutes=minutes,
        kind="grant",
        reference="2027A award pool",
    )


def post(store: Store, delta: int, kind: str, **overrides: object) -> dict:
    kwargs: dict[str, object] = {
        "actor": ACTOR,
        "institution_code": "astro-inst",
        "delta_minutes": delta,
        "kind": kind,
    }
    kwargs.update(overrides)
    return post_credit_transaction(store, **kwargs)  # type: ignore[arg-type]


def test_open_account_and_grant(assets: Store) -> None:
    with raises_code(NotFoundError, "credit_account_not_found"):
        get_credit_account(assets, "astro-inst")
    account = open_credit_account(assets, actor=ACTOR, institution_code="astro-inst")
    assert account["balance_minutes"] == 0
    with raises_code(ConflictError, "credit_account_exists"):
        open_credit_account(assets, actor=ACTOR, institution_code="astro-inst")
    with raises_code(NotFoundError, "institution_not_found"):
        open_credit_account(assets, actor=ACTOR, institution_code="nowhere")
    entry = post(assets, 600, "grant", reference="pool")
    assert entry["delta_minutes"] == 600 and entry["balance_minutes"] == 600
    assert entry["actor"] == ACTOR
    rows, total = list_credit_accounts(assets)
    assert total == 1 and rows[0]["balance_minutes"] == 600


def test_balance_never_goes_negative(assets: Store) -> None:
    funded(assets, 300)
    with raises_code(ConflictError, "insufficient_credit_minutes"):
        post(assets, -301, "expiry")
    assert get_credit_account(assets, "astro-inst")["balance_minutes"] == 300
    entry = post(assets, -300, "expiry", reference="end of cycle")
    assert entry["balance_minutes"] == 0  # exactly empty is allowed
    with raises_code(ConflictError, "insufficient_credit_minutes"):
        post(assets, -1, "adjustment", reason="correction")


def test_manual_kind_and_sign_rules(assets: Store) -> None:
    funded(assets)
    with pytest.raises(ValidationError):  # allocation-charge is system-only
        post(assets, -60, "allocation-charge")
    with pytest.raises(ValidationError):  # refund is system-only too
        post(assets, 60, "refund")
    with raises_code(ValidationError, "zero_credit_delta"):
        post(assets, 0, "grant")
    with raises_code(ValidationError, "credit_delta_sign"):
        post(assets, -60, "purchase")
    with raises_code(ValidationError, "credit_delta_sign"):
        post(assets, 60, "expiry")
    with raises_code(ValidationError, "adjustment_reason_required"):
        post(assets, -60, "adjustment")
    entry = post(assets, -60, "adjustment", reason="double-counted grant")
    assert entry["balance_minutes"] == 540 and entry["reason"] == "double-counted grant"
    entry = post(assets, 120, "purchase", reference="invoice inv-1")
    assert entry["balance_minutes"] == 660


def test_ledger_listing_and_verify(assets: Store) -> None:
    funded(assets, 600)
    post(assets, -120, "expiry")
    post(assets, 60, "purchase")
    rows, total = list_credit_transactions(assets, institution_code="astro-inst")
    assert total == 3 and [row["kind"] for row in rows] == ["purchase", "expiry", "grant"]
    rows, total = list_credit_transactions(assets, kind="grant")
    assert total == 1 and rows[0]["delta_minutes"] == 600
    with raises_code(NotFoundError, "institution_not_found"):
        list_credit_transactions(assets, institution_code="nowhere")
    report = verify_credits(assets)
    assert report == {"ok": True, "accounts_checked": 1, "mismatches": []}
    # Simulate manual database surgery: balance no longer matches the ledger.
    assets.conn.execute(
        "UPDATE credit_accounts SET balance_minutes = 999 WHERE institution_code = 'astro-inst'"
    )
    report = verify_credits(assets)
    assert report["ok"] is False
    mismatches = report["mismatches"]
    assert isinstance(mismatches, list)
    assert mismatches[0]["balance_minutes"] == 999
    assert mismatches[0]["ledger_minutes"] == 540


def test_posting_requires_an_account(assets: Store) -> None:
    with raises_code(NotFoundError, "credit_account_not_found"):
        post(assets, 600, "grant")


def test_allocation_charge_and_refund_lifecycle(store: Store) -> None:
    from astrovault.allocations import award_allocation, decline_allocation, expire_allocation
    from tests.test_reviews_allocations import accepted_proposal

    accepted_proposal(store)  # prop-1, requested 40h, PI at astro-inst
    funded(store, 900)
    award = award_allocation(
        store,
        actor=ACTOR,
        proposal_code="prop-1",
        telescope_code="tel-1",
        allocated_hours="10",
        charge_credits=True,
    )
    assert award["charged_minutes"] == 600
    assert award["credit_institution_code"] == "astro-inst"
    assert award["charge_unfunded"] is False
    assert get_credit_account(store, "astro-inst")["balance_minutes"] == 300
    rows, _total = list_credit_transactions(store, kind="allocation-charge")
    assert rows[0]["delta_minutes"] == -600
    assert rows[0]["reference"] == f"allocation:{award['id']}"
    declined = decline_allocation(store, actor=ACTOR, allocation_id=int(award["id"]))
    assert declined["credit_refunded"] is True
    assert get_credit_account(store, "astro-inst")["balance_minutes"] == 900
    rows, _total = list_credit_transactions(store, kind="refund")
    assert rows[0]["delta_minutes"] == 600
    # A second charged award that expires refunds the same way, once.
    award = award_allocation(
        store,
        actor=ACTOR,
        proposal_code="prop-1",
        telescope_code="tel-1",
        allocated_hours="5",
        charge_credits=True,
    )
    expire_allocation(store, actor=ACTOR, allocation_id=int(award["id"]))
    assert get_credit_account(store, "astro-inst")["balance_minutes"] == 900
    assert verify_credits(store)["ok"] is True


def test_allocation_charge_refuses_short_balance_unless_unfunded(store: Store) -> None:
    from astrovault.allocations import award_allocation, decline_allocation
    from tests.test_reviews_allocations import accepted_proposal

    accepted_proposal(store)
    # No credit account at all: charging refuses the whole award.
    with raises_code(ConflictError, "insufficient_credit_minutes"):
        award_allocation(
            store,
            actor=ACTOR,
            proposal_code="prop-1",
            telescope_code="tel-1",
            allocated_hours="10",
            charge_credits=True,
        )
    funded(store, 300)  # account exists but cannot cover 600 minutes
    with raises_code(ConflictError, "insufficient_credit_minutes"):
        award_allocation(
            store,
            actor=ACTOR,
            proposal_code="prop-1",
            telescope_code="tel-1",
            allocated_hours="10",
            charge_credits=True,
        )
    award = award_allocation(
        store,
        actor=ACTOR,
        proposal_code="prop-1",
        telescope_code="tel-1",
        allocated_hours="10",
        charge_credits=True,
        allow_unfunded=True,
    )
    assert award["charge_unfunded"] is True and award["charged_minutes"] == 0
    assert get_credit_account(store, "astro-inst")["balance_minutes"] == 300
    declined = decline_allocation(store, actor=ACTOR, allocation_id=int(award["id"]))
    assert declined["credit_refunded"] is False  # nothing was debited
    assert get_credit_account(store, "astro-inst")["balance_minutes"] == 300
    # Uncharged awards (the default) never touch credits.
    plain = award_allocation(
        store,
        actor=ACTOR,
        proposal_code="prop-1",
        telescope_code="tel-1",
        allocated_hours="1",
    )
    assert plain["charged_minutes"] == 0 and plain["credit_institution_code"] is None
