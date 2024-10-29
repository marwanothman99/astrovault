"""Data rights: proprietary periods, embargo computation, extensions.

Each observing cycle declares a default proprietary period in whole
months (``proprietary_months``, default 12; 0 means no embargo). When
a data product is created without an explicit ``proprietary_until``,
the embargo is computed from the observation date — the exposure's
start date when an exposure is given, otherwise the run's start date —
plus the policy of the cycle behind the run's allocation/proposal.
An explicit ``proprietary_until`` always wins over the policy; the
precedence is: explicit date, then cycle policy, then (policy 0) no
embargo. Changing a cycle's policy affects only products created
afterwards; existing embargoes move only through an approved
extension (below).

Month arithmetic is calendar arithmetic with day clamping: adding
months keeps the day of month where possible and clamps to the last
day of the target month otherwise, so 2027-01-31 plus one month is
2027-02-28 (2028-02-29 in a leap year), never 2027-03-03.
"""

from __future__ import annotations

import calendar
from datetime import date, timedelta

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import EXTENSION_STATUSES, EXTENSION_TRANSITIONS
from astrovault.errors import ConflictError, PermissionDeniedError, StateError
from astrovault.store import Row, Store

MAX_PROPRIETARY_MONTHS = 120
MAX_EXTENSION_MONTHS = 60


def add_months(day: date, months: int) -> date:
    """``day`` plus whole calendar months, clamping the day (module doc)."""
    months = v.require_int(months, "months", minimum=0, maximum=1200)
    total = day.year * 12 + (day.month - 1) + months
    year, month = divmod(total, 12)
    month += 1
    clamped = min(day.day, calendar.monthrange(year, month)[1])
    return date(year, month, clamped)


def cycle_policy_months(store: Store, cycle_code: str) -> int:
    cycle = store.fetch("observing_cycles", cycle_code, "cycle")
    return int(cycle["proprietary_months"])


def set_cycle_proprietary_months(
    store: Store, *, actor: str, cycle_code: str, proprietary_months: int
) -> Row:
    """Change a cycle's default proprietary period (future products)."""
    actor = v.require_actor(actor)
    cycle_code = v.require_code(cycle_code, "cycle_code")
    months = v.require_int(
        proprietary_months,
        "proprietary_months",
        minimum=0,
        maximum=MAX_PROPRIETARY_MONTHS,
    )
    with store.transaction():
        cycle = store.fetch("observing_cycles", cycle_code, "cycle")
        rc.update_row(store, "observing_cycles", cycle_code, {"proprietary_months": months})
        store.audit(
            actor,
            "cycle.set_proprietary_months",
            "cycle",
            cycle_code,
            {"from": cycle["proprietary_months"], "to": months},
        )
        return store.fetch("observing_cycles", cycle_code, "cycle")


def computed_embargo(store: Store, *, run_code: str | None, exposure: Row | None) -> str | None:
    """Policy embargo for a new product, or None when the policy is 0.

    The observation date is the exposure start when an exposure is
    given, else the run start; the policy is the cycle behind the
    run's allocation and proposal. Returns an ISO date.
    """
    if run_code is None:
        return None
    row = store.query_one(
        "SELECT r.starts_at, c.code AS cycle_code, c.proprietary_months "
        "FROM observing_runs r "
        "JOIN allocations a ON a.id = r.allocation_id "
        "JOIN proposals p ON p.code = a.proposal_code "
        "JOIN observing_cycles c ON c.code = p.cycle_code WHERE r.code = ?",
        (run_code,),
    )
    if row is None:
        return None
    months = int(row["proprietary_months"])
    if months == 0:
        return None
    observed = str(exposure["started_at"])[:10] if exposure else str(row["starts_at"])[:10]
    return add_months(v.parse_date(observed, "observed_on"), months).isoformat()


# --- Extensions: segregated request/approve moving the embargo ---


def request_extension(
    store: Store, *, actor: str, product_code: str, extension_months: int, reason: str
) -> Row:
    actor = v.require_actor(actor)
    product_code = v.require_code(product_code, "product_code")
    months = v.require_int(
        extension_months, "extension_months", minimum=1, maximum=MAX_EXTENSION_MONTHS
    )
    reason = v.require_text(reason, "reason")
    with store.transaction():
        product = store.fetch("data_products", product_code, "product")
        if product["status"] == "withdrawn":
            raise StateError(f"product {product_code} is withdrawn", code="product_withdrawn")
        if product["proprietary_until"] is None:
            raise ConflictError(
                f"product {product_code} has no proprietary period to extend",
                code="no_embargo_to_extend",
            )
        extension_id = rc.insert_row(
            store,
            "data_rights_extensions",
            {
                "product_code": product_code,
                "requested_by": actor,
                "extension_months": months,
                "reason": reason,
                "status": "pending",
                "previous_proprietary_until": product["proprietary_until"],
            },
        )
        store.audit(
            actor,
            "rights.request_extension",
            "product",
            product_code,
            {"extension": extension_id, "months": months},
        )
        return rc.fetch_by_id(store, "data_rights_extensions", extension_id, "extension")


def _decide_extension(
    store: Store, *, actor: str, extension_id: int, decision: str, reason: str
) -> Row:
    actor = v.require_actor(actor)
    extension_id = v.require_int(extension_id, "extension_id", minimum=1, maximum=10**12)
    reason = v.optional_text(reason, "reason")
    if decision == "rejected" and not reason:
        reason = v.require_text(reason, "reason")
    with store.transaction():
        row = rc.fetch_by_id(store, "data_rights_extensions", extension_id, "extension")
        rc.check_transition(str(row["status"]), decision, EXTENSION_TRANSITIONS, "extension")
        if actor == row["requested_by"]:
            raise PermissionDeniedError(
                f"actor {actor} requested extension {extension_id} and cannot "
                "decide it; approval is segregated",
                code="extension_segregation",
            )
        values: dict[str, object] = {
            "status": decision,
            "decided_by": actor,
            "decision_reason": reason,
            "decided_at": rc.now_text(),
        }
        detail: dict[str, object] = {"extension": extension_id, "decision": decision}
        if decision == "approved":
            product = store.fetch("data_products", str(row["product_code"]), "product")
            if product["status"] == "withdrawn":
                raise StateError(
                    f"product {row['product_code']} is withdrawn", code="product_withdrawn"
                )
            if product["proprietary_until"] != row["previous_proprietary_until"]:
                raise ConflictError(
                    f"product {row['product_code']} embargo moved to "
                    f"{product['proprietary_until']} since extension "
                    f"{extension_id} was requested against "
                    f"{row['previous_proprietary_until']}; request a fresh extension",
                    code="extension_stale",
                )
            new_until = add_months(
                v.parse_date(str(row["previous_proprietary_until"]), "proprietary_until"),
                int(row["extension_months"]),
            ).isoformat()
            values["new_proprietary_until"] = new_until
            rc.update_row(
                store, "data_products", str(row["product_code"]), {"proprietary_until": new_until}
            )
            detail.update({"months": row["extension_months"], "proprietary_until": new_until})
        rc.update_row(store, "data_rights_extensions", extension_id, values)
        store.audit(
            actor, f"rights.{decision}_extension", "product", str(row["product_code"]), detail
        )
        return rc.fetch_by_id(store, "data_rights_extensions", extension_id, "extension")


def approve_extension(store: Store, *, actor: str, extension_id: int, reason: str = "") -> Row:
    """Approve: embargo moves by the exact months, atomically with audit."""
    return _decide_extension(
        store, actor=actor, extension_id=extension_id, decision="approved", reason=reason
    )


def reject_extension(store: Store, *, actor: str, extension_id: int, reason: str) -> Row:
    return _decide_extension(
        store, actor=actor, extension_id=extension_id, decision="rejected", reason=reason
    )


def get_extension(store: Store, extension_id: int) -> Row:
    extension_id = v.require_int(extension_id, "extension_id", minimum=1, maximum=10**12)
    return rc.fetch_by_id(store, "data_rights_extensions", extension_id, "extension")


def list_extensions(
    store: Store,
    *,
    product_code: str | None = None,
    status: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    return rc.paged_table(
        store,
        "data_rights_extensions",
        equals={
            "product_code": v.optional_code(product_code, "product_code"),
            "status": v.optional_choice(status, EXTENSION_STATUSES, "status"),
        },
        order_by="id",
        limit=limit,
        offset=offset,
    )


def public_release_report(
    store: Store, *, as_of: str, within_days: int = 90, limit: int = 100, offset: int = 0
) -> dict[str, object]:
    """Upcoming embargo expiries: products becoming public in the window.

    A product is embargoed through ``proprietary_until`` inclusive and
    public the day after, so the release date reported is
    ``proprietary_until + 1 day``. The window is releases with
    ``as_of <= proprietary_until <= as_of + within_days`` over
    non-withdrawn products, soonest first, with embargoed/public
    totals as of the same date.
    """
    on = v.parse_date(as_of, "as_of")
    within = v.require_int(within_days, "within_days", minimum=0, maximum=3650)
    until = on + timedelta(days=within)
    rows, total = rc.paged_rows(
        store,
        select="code, product_type, status, proprietary_until, size_bytes",
        from_sql="FROM data_products",
        where="WHERE status != 'withdrawn' AND proprietary_until IS NOT NULL "
        "AND proprietary_until >= :as_of AND proprietary_until <= :until",
        params={"as_of": on.isoformat(), "until": until.isoformat()},
        order_by="proprietary_until, code",
        limit=limit,
        offset=offset,
    )
    for row in rows:
        release = v.parse_date(str(row["proprietary_until"]), "proprietary_until")
        row["public_from"] = (release + timedelta(days=1)).isoformat()
    counts = store.query_one(
        "SELECT COALESCE(SUM(status != 'withdrawn' AND proprietary_until IS NOT NULL "
        "AND proprietary_until >= :as_of), 0) AS embargoed, "
        "COALESCE(SUM(status != 'withdrawn' AND (proprietary_until IS NULL "
        "OR proprietary_until < :as_of)), 0) AS public, "
        "(SELECT COUNT(*) FROM data_rights_extensions WHERE status = 'pending') "
        "AS pending_extensions FROM data_products",
        {"as_of": on.isoformat()},
    )
    return {
        "as_of": on.isoformat(),
        "within_days": within,
        "until": until.isoformat(),
        "upcoming": rows,
        "upcoming_count": total,
        "embargoed_count": int(counts["embargoed"]) if counts else 0,
        "public_count": int(counts["public"]) if counts else 0,
        "pending_extensions": int(counts["pending_extensions"]) if counts else 0,
    }
