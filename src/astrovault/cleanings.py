"""Mirror cleanings: measured reflectivity before and after.

A cleaning records its method (CO2 snow, wet wash, contact), the
measured reflectivity either side of the work, and optionally the
staff operator who did it. The gain is computed, never stored, and
may be negative — a cleaning that damaged the coating is recorded
honestly, not refused into invisibility. The one hard bound is the
fresh-coating cap of the mirror's coating: no cleaning restores more
reflectivity than a fresh coating of that type holds, so a result
above the cap is a recording error. Recording a cleaning also writes
the matching ``clean`` mirror event in the same transaction. A mirror
in coating or retired cannot be cleaned; an installed one can (in-situ
CO2 snow is routine) and so can a stored one.

The recorded row also carries the degradation model's prediction
for the cleaning date and the before-measurement's variance
against it. A mirror cleaned back to prediction is merely dirty;
a mirror whose before-measurement keeps landing below prediction
is ageing faster than its declared rate, and one whose gains
shrink toward zero is telling the recoat planner that cleaning
has stopped buying reflectivity. The effectiveness report
aggregates exactly that history per mirror — count, total, mean,
best and worst gain, last cleaning, method mix — worst mean
first, so the mirrors to argue about surface without anyone
re-reading the raw log. Cleanings are recorded in time order per
mirror like every other event, and a second cleaning at the same
instant is a conflict, not a correction.
"""

from __future__ import annotations

from astrovault import validation_text as vt
from astrovault.errors import conflict, state
from astrovault.facility_common import parse_at
from astrovault.mirror_events import check_event_order, insert_mirror_event
from astrovault.mirror_model import predicted_reflectivity_bps, require_reflectivity_within_cap
from astrovault.registry_list import page_bounds
from astrovault.registry_shapes import child_lister
from astrovault.registry_write import fetch_by_id, insert_audited_row
from astrovault.staff import require_active_staff
from astrovault.store import Row, Store
from astrovault.validation_dates import parse_date
from astrovault.validation_numbers import require_id, require_int, round_half_even_div
from astrovault.vocab_optics import CLEANING_METHODS


def enrich_cleaning(row: Row) -> Row:
    """Attach the computed gain in basis points."""
    row["gain_bps"] = int(row["reflectivity_after_bps"]) - int(row["reflectivity_before_bps"])
    return row


def _with_prediction(store: Store, row: Row) -> Row:
    """Gain plus the model prediction the before-measurement faced."""
    mirror = store.fetch("mirrors", str(row["mirror_code"]), "mirror")
    coated_on = parse_date(str(mirror["coated_on"]), "coated_on")
    cleaned_on = parse_date(str(row["cleaned_at"])[:10], "cleaned_at")
    predicted = predicted_reflectivity_bps(
        int(mirror["reflectivity_bps"]),
        str(mirror["coating"]),
        coated_on,
        max(cleaned_on, coated_on),
    )
    enrich_cleaning(row)
    row["predicted_reflectivity_bps"] = predicted
    row["before_variance_bps"] = int(row["reflectivity_before_bps"]) - predicted
    return row


def record_cleaning(
    store: Store,
    *,
    actor: str,
    mirror_code: str,
    cleaned_at: str,
    method: str,
    reflectivity_before_bps: int,
    reflectivity_after_bps: int,
    operator_staff_code: str | None = None,
    notes: str = "",
) -> Row:
    actor = vt.require_actor(actor)
    mirror_code = vt.require_code(mirror_code, "mirror_code")
    method = vt.require_choice(method, CLEANING_METHODS, "method")
    at = parse_at(cleaned_at, "cleaned_at")
    before = require_int(
        reflectivity_before_bps, "reflectivity_before_bps", minimum=1, maximum=10_000
    )
    after = require_int(reflectivity_after_bps, "reflectivity_after_bps", minimum=1, maximum=10_000)
    operator = vt.optional_code(operator_staff_code, "operator_staff_code")
    notes = vt.optional_text(notes, "notes")
    with store.transaction():
        mirror = store.fetch("mirrors", mirror_code, "mirror")
        if mirror["status"] not in ("installed", "stored"):
            raise state(
                "mirror_not_cleanable",
                f"mirror {mirror_code} is {mirror['status']}; only an "
                "installed or stored mirror can be cleaned",
            )
        require_reflectivity_within_cap(str(mirror["coating"]), after, "reflectivity_after_bps")
        if operator is not None:
            require_active_staff(store, operator)
        check_event_order(store, mirror_code, at)
        duplicate = store.query_one(
            "SELECT id FROM mirror_cleanings WHERE mirror_code = ? AND cleaned_at = ?",
            (mirror_code, at),
        )
        if duplicate is not None:
            raise conflict(
                "cleaning_exists",
                f"mirror {mirror_code} already has a cleaning at {at}",
            )
        row = insert_audited_row(
            store,
            "mirror_cleanings",
            {
                "mirror_code": mirror_code,
                "cleaned_at": at,
                "method": method,
                "reflectivity_before_bps": before,
                "reflectivity_after_bps": after,
                "operator_staff_code": operator,
                "notes": notes,
            },
            actor,
            "cleaning.record",
            mirror=mirror_code,
            method=method,
            gain_bps=after - before,
            operator=operator,
        )
        insert_mirror_event(
            store,
            mirror_code=mirror_code,
            event="clean",
            occurred_at=at,
            actor=actor,
            notes=notes,
            reflectivity_bps=after,
        )
        return _with_prediction(store, row)


def get_cleaning(store: Store, cleaning_id: int) -> Row:
    row = fetch_by_id(store, "mirror_cleanings", require_id(cleaning_id, "id"), "cleaning")
    return _with_prediction(store, row)


list_cleanings = child_lister(
    "mirror_cleanings",
    "cleaned_at DESC, id DESC",
    (
        ("mirror_code", None),
        ("method", CLEANING_METHODS),
        ("operator_staff_code", None),
    ),
    parent=("mirror_code", "mirrors", "mirror"),
    enrich=enrich_cleaning,
)


def cleaning_effectiveness_report(
    store: Store,
    *,
    mirror_code: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> dict[str, object]:
    """Per-mirror cleaning gain history, worst mean gain first.

    Each judged mirror reports its cleaning count, total/mean/best/
    worst gain in basis points (mean round-half-even), last cleaning
    instant, and method mix, so a mirror whose cleanings no longer
    help — or actively hurt — is visible before the recoat decision.
    Mirrors never cleaned are absent; the count of judged mirrors
    rides beside the records.
    """
    mirror_code = vt.optional_code(mirror_code, "mirror_code")
    if mirror_code is not None:
        store.fetch("mirrors", mirror_code, "mirror")
    rows = store.query(
        "SELECT mirror_code, COUNT(*) AS cleanings, "
        "SUM(reflectivity_after_bps - reflectivity_before_bps) AS total_gain_bps, "
        "MAX(reflectivity_after_bps - reflectivity_before_bps) AS best_gain_bps, "
        "MIN(reflectivity_after_bps - reflectivity_before_bps) AS worst_gain_bps, "
        "MAX(cleaned_at) AS last_cleaned_at "
        "FROM mirror_cleanings "
        "WHERE (:mirror IS NULL OR mirror_code = :mirror) "
        "GROUP BY mirror_code",
        {"mirror": mirror_code},
    )
    method_rows = store.query(
        "SELECT mirror_code, method, COUNT(*) AS n FROM mirror_cleanings "
        "WHERE (:mirror IS NULL OR mirror_code = :mirror) "
        "GROUP BY mirror_code, method ORDER BY mirror_code, method",
        {"mirror": mirror_code},
    )
    methods: dict[str, dict[str, int]] = {}
    for row in method_rows:
        methods.setdefault(str(row["mirror_code"]), {})[str(row["method"])] = int(row["n"])
    records: list[Row] = []
    for row in rows:
        count = int(row["cleanings"])
        total_gain = int(row["total_gain_bps"])
        records.append(
            {
                "mirror_code": row["mirror_code"],
                "cleanings": count,
                "total_gain_bps": total_gain,
                "mean_gain_bps": round_half_even_div(total_gain, count),
                "best_gain_bps": int(row["best_gain_bps"]),
                "worst_gain_bps": int(row["worst_gain_bps"]),
                "last_cleaned_at": row["last_cleaned_at"],
                "methods": methods.get(str(row["mirror_code"]), {}),
            }
        )
    records.sort(key=lambda item: (int(item["mean_gain_bps"]), str(item["mirror_code"])))
    limit, offset = page_bounds(limit, offset)
    return {
        "mirror_code": mirror_code,
        "mirrors_judged": len(records),
        "records": records[offset : offset + limit],
        "total": len(records),
    }
