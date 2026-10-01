"""Antenna arrays: named membership and derived baseline geometry.

An array is a name, a lifecycle status, and a membership list
of dishes. Everything an operator actually asks about an array
-- how many antennas, how many baselines ``n(n-1)/2``, the
shortest and longest baseline -- is derived from membership
and surveyed positions at read time, never stored, so the
answer cannot disagree with the dishes currently declared.
Membership changes are audited acts: adding a dish that is
already a member is a conflict, not a silent no-op, because a
duplicated member would inflate the baseline count; removing
a non-member is likewise refused by name. An array may span
sites (very-long-baseline arrays do), and membership does not
require the dish to be operational -- a dish in maintenance is
still a member whose baselines exist geometrically, even
though uv coverage excludes it until it returns.
The array summary on ``show`` carries the derived counts and
baseline extremes; the list carries member and baseline counts
per array from one grouped query. The full pair list is the
``baselines`` report, paged, with exact ENU differences and
squared lengths beside the rounded length.

Why membership is rows, not a list column
----------------------------------------
Membership could have been a comma-separated column on the
array, and every derived count would still compute. Rows won
because membership is audited individually -- who added this
dish, when, with what note -- and because the uniqueness
constraint makes double-counting a database refusal rather
than a domain hope. The grouped count behind the list view
and the pair enumeration behind baselines read the same rows,
so the count an operator sees in a list and the pairs in a
baseline report cannot disagree about who belongs. Removing
a member deletes only the membership row; the dish, its
survey, and its history in other arrays are untouched, which
is what makes reconfiguring an array for a new observing
season a safe, reversible act rather than a destructive one.
"""

from __future__ import annotations

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_radio as vr
from astrovault.errors import conflict, missing
from astrovault.radio_baselines import AntennaPosition, baseline_extremes, baselines_of
from astrovault.registry_list import Page
from astrovault.registry_shapes import (
    child_lister,
    entity_shapes,
    inserter,
    like_extra,
    query_lister,
)
from astrovault.registry_write import (
    add_notes_change,
    apply_update,
    coded_values,
    insert_audited_row,
    require_changes,
)
from astrovault.store import Row, Store

_insert = inserter("antenna_arrays", "antenna_array")
_get_plain, _list_plain, set_array_status = entity_shapes(
    "antenna_arrays",
    "antenna_array",
    vr.ARRAY_STATUSES,
    vr.ARRAY_TRANSITIONS,
    ("code", "name", "notes"),
)


def _counted(row: Row) -> Row:
    """Baseline count derived from the grouped member count."""
    members = int(row["antenna_count"])
    row["baseline_count"] = members * (members - 1) // 2
    return row


list_arrays = query_lister(
    "a.*, (SELECT COUNT(*) FROM array_antennas m WHERE m.array_code = a.code) " "AS antenna_count",
    "FROM antenna_arrays a",
    "a.code",
    {"status": ("a.status", vr.ARRAY_STATUSES)},
    enrich=_counted,
    extra=like_extra("a.code", "a.name", "a.notes"),
)

list_members = child_lister(
    "array_antennas",
    "antenna_code",
    (("array_code", None), ("antenna_code", None)),
    parent=("array_code", "antenna_arrays", "antenna_array"),
)


def member_positions(store: Store, array_code: str) -> list[AntennaPosition]:
    """Member dishes as geometry inputs, ordered by antenna code."""
    rows = store.query(
        "SELECT a.code, a.site_code, a.status, a.east_milli_m, "
        "a.north_milli_m, a.up_milli_m FROM array_antennas m "
        "JOIN antennas a ON a.code = m.antenna_code "
        "WHERE m.array_code = ? ORDER BY a.code",
        (array_code,),
    )
    return [
        AntennaPosition(
            code=str(row["code"]),
            site_code=str(row["site_code"]),
            status=str(row["status"]),
            east_milli_m=int(row["east_milli_m"]),
            north_milli_m=int(row["north_milli_m"]),
            up_milli_m=int(row["up_milli_m"]),
        )
        for row in rows
    ]


def _summary_fields(store: Store, array_code: str) -> dict[str, object]:
    """Derived member, baseline, and extreme-baseline figures."""
    positions = member_positions(store, array_code)
    baselines = baselines_of(positions)
    shortest, longest = baseline_extremes(baselines)
    operational = sum(1 for item in positions if item.status == "operational")
    return {
        "antenna_count": len(positions),
        "operational_antenna_count": operational,
        "baseline_count": len(baselines),
        "site_codes": sorted({item.site_code for item in positions}),
        "min_baseline_milli_m": shortest.length_milli_m if shortest else None,
        "min_baseline_m": vn.format_milli(shortest.length_milli_m) if shortest else None,
        "max_baseline_milli_m": longest.length_milli_m if longest else None,
        "max_baseline_m": vn.format_milli(longest.length_milli_m) if longest else None,
    }


def get_array(store: Store, code: str) -> Row:
    """One array with its derived membership and baseline summary."""
    row = _get_plain(store, code)
    row.update(_summary_fields(store, str(row["code"])))
    return row


def create_array(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    status: str = "operational",
    notes: str = "",
) -> Row:
    """Declare one named array, initially with no members, audited."""
    actor, code = vt.require_actor_code(actor, code)
    values = coded_values(
        code,
        status=vt.require_choice(status, vr.ARRAY_STATUSES, "status"),
        name=vt.require_text(name, "name"),
        notes=vt.optional_text(notes, "notes"),
    )
    row = _insert(store, values, actor, name=values["name"])
    row.update(_summary_fields(store, code))
    return row


def update_array(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str | None = None,
    notes: str | None = None,
) -> Row:
    """Correct the array name or notes; membership moves separately."""
    actor, code = vt.require_actor_code(actor, code)
    changes: dict[str, object] = {}
    if name is not None:
        changes["name"] = vt.require_text(name, "name")
    add_notes_change(changes, notes)
    require_changes(changes)
    with store.transaction():
        store.fetch("antenna_arrays", code, "antenna_array")
        apply_update(
            store,
            actor,
            code,
            changes,
            "antenna_array.update",
            {"fields": sorted(changes)},
            table="antenna_arrays",
            label="antenna_array",
        )
    return get_array(store, code)


def _membership_pair(
    store: Store, actor: str, code: str, antenna_code: str
) -> tuple[str, str, str]:
    """Validated actor/array/antenna with both records fetched.

    Callers run this inside their transaction, so the existence
    checks and the membership write commit or roll back together.
    """
    actor, code = vt.require_actor_code(actor, code)
    antenna_code = vt.require_code(antenna_code, "antenna_code")
    store.fetch("antenna_arrays", code, "antenna_array")
    store.fetch("antennas", antenna_code, "antenna")
    return actor, code, antenna_code


def add_antenna(store: Store, *, actor: str, code: str, antenna_code: str, notes: str = "") -> Row:
    """Add one dish to an array's membership, audited.

    ``code`` is the array. A duplicate membership conflicts by
    name; the array summary after the add rides in the payload
    so the new baseline count is visible in the same answer.
    """
    with store.transaction():
        actor, code, antenna_code = _membership_pair(store, actor, code, antenna_code)
        existing = store.query_one(
            "SELECT id FROM array_antennas WHERE array_code = ? AND antenna_code = ?",
            (code, antenna_code),
        )
        if existing is not None:
            raise conflict(
                "array_antenna_exists",
                f"antenna {antenna_code} is already a member of array {code}",
            )
        members = store.query_one(
            "SELECT COUNT(*) AS n FROM array_antennas WHERE array_code = ?", (code,)
        )
        if members is not None and int(members["n"]) >= vr.MAX_ARRAY_ANTENNAS:
            raise conflict(
                "array_full",
                f"array {code} already holds {vr.MAX_ARRAY_ANTENNAS} antennas",
            )
        row = insert_audited_row(
            store,
            "array_antennas",
            {
                "array_code": code,
                "antenna_code": antenna_code,
                "notes": vt.optional_text(notes, "notes"),
            },
            actor,
            "antenna_array.add_antenna",
            array_code=code,
            antenna_code=antenna_code,
        )
        row.update(_summary_fields(store, code))
        return row


def remove_antenna(store: Store, *, actor: str, code: str, antenna_code: str) -> Row:
    """Remove one dish from an array's membership, audited.

    The dish itself stays declared; only the membership row
    goes. Removing a non-member is a typed not-found naming
    both codes, never a silent success.
    """
    with store.transaction():
        actor, code, antenna_code = _membership_pair(store, actor, code, antenna_code)
        existing = store.query_one(
            "SELECT * FROM array_antennas WHERE array_code = ? AND antenna_code = ?",
            (code, antenna_code),
        )
        if existing is None:
            raise missing(
                "array_antenna_not_found",
                f"antenna {antenna_code} is not a member of array {code}",
            )
        store.conn.execute(
            "DELETE FROM array_antennas WHERE array_code = ? AND antenna_code = ?",
            (code, antenna_code),
        )
        store.audit_action(
            actor,
            "antenna_array.remove_antenna",
            str(existing["id"]),
            array_code=code,
            antenna_code=antenna_code,
        )
        existing.update(_summary_fields(store, code))
        return existing


def baselines_report(
    store: Store, code: str, limit: int = 100, offset: int = 0
) -> dict[str, object]:
    """Every pair baseline of one array, paged, with exact lengths.

    Rows carry the ENU difference in milli-metres, the exact
    squared length, and the rounded length with its decimal
    spelling. The header repeats the derived counts and
    extremes so a page still states the whole array's shape.
    """
    code = vt.require_code(code)
    page = Page(limit=limit, offset=offset)
    store.fetch("antenna_arrays", code, "antenna_array")
    baselines = baselines_of(member_positions(store, code))
    rows = [
        {
            "antenna_a": item.antenna_a,
            "antenna_b": item.antenna_b,
            "east_milli_m": item.east_milli_m,
            "north_milli_m": item.north_milli_m,
            "up_milli_m": item.up_milli_m,
            "length_squared_milli_m2": item.length_squared_milli_m2,
            "length_milli_m": item.length_milli_m,
            "length_m": vn.format_milli(item.length_milli_m),
        }
        for item in baselines[page.offset : page.offset + page.limit]
    ]
    return {
        "array_code": code,
        **_summary_fields(store, code),
        "rows": rows,
        "total": len(baselines),
        "limit": page.limit,
        "offset": page.offset,
    }
