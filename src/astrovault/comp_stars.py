"""Comparison stars and differential photometry calibration.

A comparison star declaration says: for this target in this
filter, that other target's magnitude is known to be X, so the
offset between its measured and known magnitude on a night is
the night's calibration error for that instrument and filter.
Differential calibration takes the exact median offset across
every declared comparison star measured that night and subtracts
it from the target's raw magnitudes: ``calibrated = raw -
offset``, integer milli-magnitude arithmetic throughout, with
the median's exact fraction reported beside its half-even
rounding so a half-milli median is visible rather than hidden.

Only ``good`` points calibrate or are calibrated; a suspect
comparison measurement must not move a zero-point. When no
comparison star was measured that night the answer is partial
(``ok`` false, exit 1 at the CLI) with the raw points listed
uncalibrated -- an honest "cannot calibrate tonight" instead of
a fabricated zero offset.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault.errors import conflict, refuse, state
from astrovault.photometry_common import (
    median_fraction,
    median_milli,
    night_window,
    optional_filter,
    parse_magnitude,
    require_filter,
)
from astrovault.photometry_points import enrich_point
from astrovault.registry_common import fetch_by_id, insert_audited_row
from astrovault.spectroscopy_common import fetch_optional_parent
from astrovault.store import Row, Store


def enrich_comp(row: Row) -> Row:
    """Decimal known-magnitude text beside the stored milli value."""
    row["known_magnitude"] = vn.format_milli(int(row["known_magnitude_milli"]))
    return row


def add_comp_star(
    store: Store,
    *,
    actor: str,
    target_code: str,
    comp_target_code: str,
    filter_name: str,
    known_magnitude: str | int | None = None,
    known_magnitude_milli: int | None = None,
    notes: str = "",
) -> Row:
    """Declare one comparison star for a target and filter, audited."""
    actor = vt.require_actor(actor)
    target_code = vt.require_code(target_code, "target_code")
    comp_target_code = vt.require_code(comp_target_code, "comp_target_code")
    if target_code == comp_target_code:
        raise refuse("comp_star_is_target", f"{target_code} cannot be its own comparison star")
    values: dict[str, object] = {
        "target_code": target_code,
        "comp_target_code": comp_target_code,
        "filter_name": require_filter(filter_name),
        "known_magnitude_milli": parse_magnitude(
            known_magnitude, known_magnitude_milli, "known_magnitude"
        ),
        "notes": vt.optional_text(notes, "notes"),
    }
    with store.transaction():
        store.fetch("targets", target_code, "target")
        store.fetch("targets", comp_target_code, "target")
        duplicate = store.query_one(
            "SELECT id FROM comp_stars WHERE target_code = ? AND comp_target_code = ? "
            "AND filter_name = ?",
            (target_code, comp_target_code, values["filter_name"]),
        )
        if duplicate is not None:
            raise conflict(
                "comp_star_exists",
                f"{comp_target_code} is already a {values['filter_name']} comparison "
                f"star for {target_code} (id {duplicate['id']})",
            )
        row = insert_audited_row(
            store,
            "comp_stars",
            values,
            actor,
            "photometry.comp-add",
            target=target_code,
            comp_target=comp_target_code,
            filter_name=values["filter_name"],
        )
        return enrich_comp(row)


def list_comp_stars(
    store: Store,
    *,
    target_code: str | None = None,
    filter_name: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    """Paged comparison declarations; a named target must exist."""
    target = fetch_optional_parent(store, target_code, "target_code", "targets", "target")
    rows, total = rc.paged_table(
        store,
        "comp_stars",
        equals={"target_code": target, "filter_name": optional_filter(filter_name)},
        order_by="target_code, filter_name, id",
        page=(limit, offset),
    )
    return [enrich_comp(row) for row in rows], total


def update_comp_star(
    store: Store,
    *,
    actor: str,
    comp_id: int,
    known_magnitude: str | int | None = None,
    known_magnitude_milli: int | None = None,
    notes: str | None = None,
) -> Row:
    """Correct a comparison star's known magnitude or notes, audited."""
    actor = vt.require_actor(actor)
    comp_id = vn.require_id(comp_id, "id")
    changes: dict[str, object] = {}
    if known_magnitude is not None or known_magnitude_milli is not None:
        changes["known_magnitude_milli"] = parse_magnitude(
            known_magnitude, known_magnitude_milli, "known_magnitude"
        )
    rc.add_notes_change(changes, notes)
    rc.require_changes(changes)
    with store.transaction():
        fetch_by_id(store, "comp_stars", comp_id, "comp_star")
        rc.update_row(store, "comp_stars", comp_id, changes)
        store.audit_action(actor, "photometry.comp-update", str(comp_id), fields=sorted(changes))
        return enrich_comp(fetch_by_id(store, "comp_stars", comp_id, "comp_star"))


def delete_comp_star(store: Store, *, actor: str, comp_id: int) -> Row:
    """Remove a comparison declaration, audited; points are untouched."""
    actor = vt.require_actor(actor)
    comp_id = vn.require_id(comp_id, "id")
    with store.transaction():
        row = fetch_by_id(store, "comp_stars", comp_id, "comp_star")
        store.conn.execute("DELETE FROM comp_stars WHERE id = ?", (comp_id,))
        store.audit_action(
            actor,
            "photometry.comp-delete",
            str(comp_id),
            target=row["target_code"],
            comp_target=row["comp_target_code"],
        )
        return enrich_comp(row)


def _night_points(
    store: Store, target_code: str, filter_name: str, instrument_code: str, night: str
) -> list[Row]:
    start, end = night_window(night)
    return store.query(
        "SELECT * FROM photometry_points WHERE target_code = ? AND filter_name = ? "
        "AND instrument_code = ? AND quality = 'good' "
        "AND observed_at >= ? AND observed_at < ? ORDER BY observed_at, id",
        (target_code, filter_name, instrument_code, start, end),
    )


def calibrate(
    store: Store,
    *,
    target_code: str,
    filter_name: str,
    instrument_code: str,
    night: str,
) -> dict[str, object]:
    """Differentially calibrate one night's points for a target.

    The offset is the exact median of (measured - known) over
    every declared comparison star's good points that night on
    that instrument in that filter; calibrated magnitudes are
    raw minus that offset, exact integer milli-magnitudes.
    """
    target_code = vt.require_code(target_code, "target_code")
    instrument_code = vt.require_code(instrument_code, "instrument_code")
    filter_name = require_filter(filter_name)
    store.fetch("targets", target_code, "target")
    store.fetch("instruments", instrument_code, "instrument")
    comps = store.query(
        "SELECT * FROM comp_stars WHERE target_code = ? AND filter_name = ? ORDER BY id",
        (target_code, filter_name),
    )
    if not comps:
        raise state(
            "no_comp_stars",
            f"{target_code} has no {filter_name} comparison stars declared",
        )
    offsets: list[Row] = []
    offset_values: list[int] = []
    for comp in comps:
        for point in _night_points(
            store, str(comp["comp_target_code"]), filter_name, instrument_code, night
        ):
            offset = int(point["magnitude_milli"]) - int(comp["known_magnitude_milli"])
            offset_values.append(offset)
            offsets.append(
                {
                    "comp_target_code": comp["comp_target_code"],
                    "point_id": point["id"],
                    "observed_at": point["observed_at"],
                    "measured_milli": point["magnitude_milli"],
                    "known_milli": comp["known_magnitude_milli"],
                    "offset_milli": offset,
                }
            )
    raw_points = _night_points(store, target_code, filter_name, instrument_code, night)
    offset_milli = median_milli(offset_values) if offset_values else None
    exact = median_fraction(offset_values) if offset_values else None
    records: list[Row] = []
    for point in raw_points:
        enriched = enrich_point(dict(point))
        calibrated = (
            int(point["magnitude_milli"]) - offset_milli if offset_milli is not None else None
        )
        records.append(
            {
                "point_id": point["id"],
                "observed_at": point["observed_at"],
                "raw_milli": point["magnitude_milli"],
                "raw": enriched["magnitude"],
                "calibrated_milli": calibrated,
                "calibrated": vn.format_milli(calibrated) if calibrated is not None else None,
                "uncertainty_milli": point["uncertainty_milli"],
            }
        )
    return {
        "ok": offset_milli is not None,
        "target_code": target_code,
        "filter_name": filter_name,
        "instrument_code": instrument_code,
        "night": night,
        "method": "differential: raw minus median comparison-star offset",
        "offset_milli": offset_milli,
        "offset_exact_milli": (
            f"{exact.numerator}/{exact.denominator}" if exact is not None else None
        ),
        "comp_offsets": offsets,
        "records": records,
        "total": len(records),
    }
