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
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_optics as vo
from astrovault.errors import conflict, state
from astrovault.facility_common import parse_at
from astrovault.mirror_events import check_event_order, insert_mirror_event
from astrovault.mirror_model import predicted_reflectivity_bps, require_reflectivity_within_cap
from astrovault.registry_shapes import child_lister
from astrovault.staff import require_active_staff
from astrovault.store import Row, Store
from astrovault.validation_dates import parse_date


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
    method = vt.require_choice(method, vo.CLEANING_METHODS, "method")
    at = parse_at(cleaned_at, "cleaned_at")
    before = vn.require_int(
        reflectivity_before_bps, "reflectivity_before_bps", minimum=1, maximum=10_000
    )
    after = vn.require_int(
        reflectivity_after_bps, "reflectivity_after_bps", minimum=1, maximum=10_000
    )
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
        cleaning_id = rc.insert_row(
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
        store.audit_action(
            actor,
            "cleaning.record",
            str(cleaning_id),
            mirror=mirror_code,
            method=method,
            gain_bps=after - before,
            operator=operator,
        )
        row = store.query_one("SELECT * FROM mirror_cleanings WHERE id = ?", (cleaning_id,))
        assert row is not None  # noqa: S101 - just inserted in this transaction
        return _with_prediction(store, row)


def get_cleaning(store: Store, cleaning_id: int) -> Row:
    row = rc.fetch_by_id(store, "mirror_cleanings", vn.require_id(cleaning_id, "id"), "cleaning")
    return _with_prediction(store, row)


list_cleanings = child_lister(
    "mirror_cleanings",
    "cleaned_at DESC, id DESC",
    (
        ("mirror_code", None),
        ("method", vo.CLEANING_METHODS),
        ("operator_staff_code", None),
    ),
    parent=("mirror_code", "mirrors", "mirror"),
    enrich=enrich_cleaning,
)
