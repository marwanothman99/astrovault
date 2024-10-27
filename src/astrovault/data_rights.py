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
from datetime import date

from astrovault import registry_common as rc
from astrovault import validation as v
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
