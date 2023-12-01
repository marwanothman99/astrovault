"""Allocation credits: prepaid telescope minutes per institution.

Each institution may hold one credit account whose ``balance_minutes`` is
maintained transactionally beside an append-only ledger
(``credit_transactions``). The balance never goes negative — there is no
overdraft: a debit beyond the balance is a typed conflict. Operators post
grants, purchases, adjustments (which require a reason), and expiries;
``allocation-charge`` and ``refund`` entries are written only by the
allocation lifecycle when an award charges the PI's institution and when a
charged award is declined or expires. :func:`verify_credits` reconciles
every stored balance against its ledger sum, set-based.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import CREDIT_KINDS, CREDIT_MANUAL_KINDS
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.store import Row, Store

MAX_CREDIT_MINUTES = 100_000 * 60
_POSITIVE_KINDS = ("grant", "purchase")
_NEGATIVE_KINDS = ("expiry",)


def open_credit_account(store: Store, *, actor: str, institution_code: str) -> Row:
    actor = v.require_actor(actor)
    institution_code = v.require_code(institution_code, "institution_code")
    with store.transaction():
        store.fetch("institutions", institution_code, "institution")
        existing = _account_row(store, institution_code)
        if existing is not None:
            raise ConflictError(
                f"institution {institution_code} already has a credit account",
                code="credit_account_exists",
            )
        rc.insert_row(
            store,
            "credit_accounts",
            {"institution_code": institution_code, "balance_minutes": 0},
        )
        store.audit(actor, "credits.open", "institution", institution_code, {})
        return get_credit_account(store, institution_code)


def _account_row(store: Store, institution_code: str) -> Row | None:
    return store.query_one(
        "SELECT * FROM credit_accounts WHERE institution_code = ?", (institution_code,)
    )


def get_credit_account(store: Store, institution_code: str) -> Row:
    institution_code = v.require_code(institution_code, "institution_code")
    store.fetch("institutions", institution_code, "institution")
    row = _account_row(store, institution_code)
    if row is None:
        raise NotFoundError(
            f"institution {institution_code} has no credit account",
            code="credit_account_not_found",
        )
    return row


def list_credit_accounts(
    store: Store, *, limit: int = 100, offset: int = 0
) -> tuple[list[Row], int]:
    return rc.paged_rows(
        store,
        select="*",
        from_sql="FROM credit_accounts",
        where="",
        params={},
        order_by="institution_code",
        limit=limit,
        offset=offset,
    )


def post_credit_transaction(
    store: Store,
    *,
    actor: str,
    institution_code: str,
    delta_minutes: int,
    kind: str,
    reference: str = "",
    reason: str = "",
) -> Row:
    """Post an operator ledger entry and move the balance atomically."""
    actor = v.require_actor(actor)
    institution_code = v.require_code(institution_code, "institution_code")
    kind = v.require_choice(kind, CREDIT_MANUAL_KINDS, "kind")
    delta = _require_delta(delta_minutes, kind)
    reason = v.optional_text(reason, "reason", max_length=500)
    if kind == "adjustment" and not reason:
        raise ValidationError("an adjustment requires a reason", code="adjustment_reason_required")
    with store.transaction():
        account = get_credit_account(store, institution_code)
        entry_id = _apply_entry(
            store,
            actor=actor,
            institution_code=institution_code,
            balance=int(account["balance_minutes"]),
            delta=delta,
            kind=kind,
            reference=v.optional_text(reference, "reference", max_length=500),
            reason=reason,
        )
        return _entry_row(store, entry_id)


def _require_delta(delta_minutes: int, kind: str) -> int:
    delta = v.require_int(
        delta_minutes, "delta_minutes", minimum=-MAX_CREDIT_MINUTES, maximum=MAX_CREDIT_MINUTES
    )
    if delta == 0:
        raise ValidationError("delta_minutes must not be zero", code="zero_credit_delta")
    if kind in _POSITIVE_KINDS and delta < 0:
        raise ValidationError(f"a {kind} must add minutes", code="credit_delta_sign")
    if kind in _NEGATIVE_KINDS and delta > 0:
        raise ValidationError(f"an {kind} must remove minutes", code="credit_delta_sign")
    return delta


def _apply_entry(
    store: Store,
    *,
    actor: str,
    institution_code: str,
    balance: int,
    delta: int,
    kind: str,
    reference: str,
    reason: str = "",
) -> int:
    """Append one ledger entry and update the balance; caller holds the txn."""
    new_balance = balance + delta
    if new_balance < 0:
        raise ConflictError(
            f"institution {institution_code} has {balance} credit minute(s); "
            f"a debit of {-delta} would overdraw the account",
            code="insufficient_credit_minutes",
        )
    entry_id = rc.insert_row(
        store,
        "credit_transactions",
        {
            "institution_code": institution_code,
            "delta_minutes": delta,
            "kind": kind,
            "reference": reference,
            "reason": reason,
            "actor": actor,
        },
        stamp_updated=False,
    )
    store.conn.execute(
        "UPDATE credit_accounts SET balance_minutes = ?, updated_at = ? "
        "WHERE institution_code = ?",
        (new_balance, rc.now_text(), institution_code),
    )
    store.audit(
        actor,
        f"credits.{kind}",
        "institution",
        institution_code,
        {"delta_minutes": delta, "balance_minutes": new_balance, "reference": reference},
    )
    return entry_id


def _entry_row(store: Store, entry_id: int) -> Row:
    row = rc.fetch_by_id(store, "credit_transactions", entry_id, "credit_transaction")
    account = _account_row(store, str(row["institution_code"]))
    row["balance_minutes"] = int(account["balance_minutes"]) if account else 0
    return row


def list_credit_transactions(
    store: Store,
    *,
    institution_code: str | None = None,
    kind: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    if institution_code is not None:
        store.fetch(
            "institutions", v.require_code(institution_code, "institution_code"), "institution"
        )
    return rc.paged_rows(
        store,
        select="*",
        from_sql="FROM credit_transactions",
        where=(
            "WHERE (:institution IS NULL OR institution_code = :institution) "
            "AND (:kind IS NULL OR kind = :kind)"
        ),
        params={
            "institution": v.optional_code(institution_code, "institution_code"),
            "kind": v.optional_choice(kind, CREDIT_KINDS, "kind"),
        },
        order_by="id DESC",
        limit=limit,
        offset=offset,
    )


def charge_allocation(
    store: Store,
    *,
    actor: str,
    institution_code: str,
    minutes: int,
    reference: str,
    allow_unfunded: bool,
) -> tuple[int, bool]:
    """Debit an award's minutes; return (charged_minutes, unfunded).

    Runs inside the award transaction. Without ``allow_unfunded`` a missing
    account or short balance refuses the award; with it, the award proceeds
    recorded unfunded and nothing is debited, so a later decline has
    nothing to refund.
    """
    account = _account_row(store, institution_code)
    balance = int(account["balance_minutes"]) if account else 0
    if account is None or balance < minutes:
        if not allow_unfunded:
            raise ConflictError(
                f"institution {institution_code} has {balance} credit minute(s); "
                f"charging this allocation needs {minutes} "
                "(pass --allow-unfunded to award without charging)",
                code="insufficient_credit_minutes",
            )
        return 0, True
    _apply_entry(
        store,
        actor=actor,
        institution_code=institution_code,
        balance=balance,
        delta=-minutes,
        kind="allocation-charge",
        reference=reference,
    )
    return minutes, False


def refund_allocation(
    store: Store, *, actor: str, institution_code: str, minutes: int, reference: str
) -> None:
    """Credit back a charged award being declined or expired (same txn)."""
    account = _account_row(store, institution_code)
    if account is None:  # charged once, so the account existed; never delete it
        raise StateError(
            f"institution {institution_code} has no credit account to refund",
            code="credit_account_missing",
        )
    _apply_entry(
        store,
        actor=actor,
        institution_code=institution_code,
        balance=int(account["balance_minutes"]),
        delta=minutes,
        kind="refund",
        reference=reference,
    )


def verify_credits(store: Store) -> dict[str, object]:
    """Reconcile every balance against its ledger sum (exit 1 on mismatch)."""
    rows = store.query(
        "SELECT a.institution_code, a.balance_minutes, "
        "COALESCE(SUM(t.delta_minutes), 0) AS ledger_minutes "
        "FROM credit_accounts a "
        "LEFT JOIN credit_transactions t ON t.institution_code = a.institution_code "
        "GROUP BY a.institution_code, a.balance_minutes "
        "HAVING a.balance_minutes != COALESCE(SUM(t.delta_minutes), 0) "
        "ORDER BY a.institution_code"
    )
    accounts = store.query_one("SELECT COUNT(*) AS n FROM credit_accounts")
    return {
        "ok": not rows,
        "accounts_checked": int(accounts["n"]) if accounts else 0,
        "mismatches": rows,
    }
