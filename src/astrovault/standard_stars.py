"""Standard-star catalogue: the magnitudes calibration anchors to.

A standard star is a code-keyed registry entry pointing at a
target, with one catalogue magnitude per filter. Status carries
the trust decision: ``candidate`` magnitudes are recorded but
anchor nothing, ``active`` standards feed zero-point and
extinction fits, and ``retired`` standards -- found variable, or
superseded by a revised catalogue -- anchor nothing again while
their history stays readable. A target may carry several
standard entries over time (a re-vetted candidate beside its
retired predecessor); the fits read active entries only, so the
operator's activation decision is the whole gate.

Catalogue magnitudes are corrected in place with an audit entry,
unlike measured points: a catalogue revision is exactly the
event the audit trail should name, and past calibrations quoted
the offset they used, so they stay reproducible without freezing
the catalogue.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_photometry as vp
from astrovault.errors import conflict
from astrovault.photometry_common import (
    optional_filter,
    optional_uncertainty,
    parse_magnitude,
    require_filter,
)
from astrovault.registry_common import fetch_by_id, insert_audited_row
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.spectroscopy_common import fetch_optional_parent
from astrovault.store import Row, Store


def _enrich_magnitude(row: Row) -> Row:
    row["magnitude"] = vn.format_milli(int(row["magnitude_milli"]))
    uncertainty = row.get("uncertainty_milli")
    row["uncertainty"] = vn.format_milli(int(uncertainty)) if uncertainty is not None else None
    return row


_insert = inserter("standard_stars", "standard_star")


def create_standard(
    store: Store,
    *,
    actor: str,
    code: str,
    target_code: str,
    status: str = "candidate",
    notes: str = "",
) -> Row:
    """Register a standard star against a target, audited."""
    actor, code = vt.require_actor_code(actor, code)
    target_code = vt.require_code(target_code, "target_code")
    values = rc.coded_values(
        code,
        status=vt.require_choice(status, vp.STANDARD_STATUSES, "status"),
        target_code=target_code,
        notes=vt.optional_text(notes, "notes"),
    )
    with store.transaction():
        store.fetch("targets", target_code, "target")
        return _insert(store, values, actor, target=target_code)


_get, _list, _set_status = entity_shapes(
    "standard_stars",
    "standard_star",
    vp.STANDARD_STATUSES,
    vp.STANDARD_TRANSITIONS,
    ("code", "notes"),
    filters=(("target_code", None),),
    parent=("target_code", "targets", "target"),
)


def get_standard(store: Store, code: str) -> Row:
    """One standard star by code."""
    return _get(store, code)


def list_standards(
    store: Store, page: rc.Page | None = None, **filters: object
) -> tuple[list[Row], int]:
    """Paged standards, filterable by target; named target must exist."""
    return _list(store, page, **filters)


def set_standard_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    """Move a standard through candidate/active/retired, audited."""
    return _set_status(store, actor=actor, code=code, status=status)


def update_standard(store: Store, *, actor: str, code: str, notes: str | None = None) -> Row:
    """Correct a standard's notes; identity and target are fixed."""
    actor, code = vt.require_actor_code(actor, code)
    changes: dict[str, object] = {}
    rc.add_notes_change(changes, notes)
    rc.require_changes(changes)
    with store.transaction():
        return rc.apply_update(
            store,
            actor,
            code,
            changes,
            "standard_star.update",
            {"fields": sorted(changes)},
            table="standard_stars",
            label="standard_star",
        )


def add_magnitude(
    store: Store,
    *,
    actor: str,
    standard_code: str,
    filter_name: str,
    magnitude: str | int | None = None,
    magnitude_milli: int | None = None,
    uncertainty: str | int | None = None,
    uncertainty_milli: int | None = None,
    notes: str = "",
) -> Row:
    """Add one catalogue magnitude to a standard, audited."""
    actor = vt.require_actor(actor)
    standard_code = vt.require_code(standard_code, "standard_code")
    values: dict[str, object] = {
        "standard_code": standard_code,
        "filter_name": require_filter(filter_name),
        "magnitude_milli": parse_magnitude(magnitude, magnitude_milli),
        "uncertainty_milli": optional_uncertainty(uncertainty, uncertainty_milli),
        "notes": vt.optional_text(notes, "notes"),
    }
    with store.transaction():
        store.fetch("standard_stars", standard_code, "standard_star")
        duplicate = store.query_one(
            "SELECT id FROM standard_star_magnitudes "
            "WHERE standard_code = ? AND filter_name = ?",
            (standard_code, values["filter_name"]),
        )
        if duplicate is not None:
            raise conflict(
                "standard_magnitude_exists",
                f"{standard_code} already has a {values['filter_name']} catalogue "
                f"magnitude (id {duplicate['id']}); update it instead",
            )
        row = insert_audited_row(
            store,
            "standard_star_magnitudes",
            values,
            actor,
            "standard_star.magnitude-add",
            standard=standard_code,
            filter_name=values["filter_name"],
        )
        return _enrich_magnitude(row)


def list_magnitudes(
    store: Store,
    *,
    standard_code: str | None = None,
    filter_name: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    """Paged catalogue magnitudes; a named standard must exist."""
    standard = fetch_optional_parent(
        store, standard_code, "standard_code", "standard_stars", "standard_star"
    )
    rows, total = rc.paged_table(
        store,
        "standard_star_magnitudes",
        equals={"standard_code": standard, "filter_name": optional_filter(filter_name)},
        order_by="standard_code, filter_name, id",
        page=(limit, offset),
    )
    return [_enrich_magnitude(row) for row in rows], total


def update_magnitude(
    store: Store,
    *,
    actor: str,
    magnitude_id: int,
    magnitude: str | int | None = None,
    magnitude_milli: int | None = None,
    uncertainty: str | int | None = None,
    uncertainty_milli: int | None = None,
    notes: str | None = None,
) -> Row:
    """Revise one catalogue magnitude, audited as a catalogue event."""
    actor = vt.require_actor(actor)
    magnitude_id = vn.require_id(magnitude_id, "id")
    changes: dict[str, object] = {}
    if magnitude is not None or magnitude_milli is not None:
        changes["magnitude_milli"] = parse_magnitude(magnitude, magnitude_milli)
    if uncertainty is not None or uncertainty_milli is not None:
        changes["uncertainty_milli"] = optional_uncertainty(uncertainty, uncertainty_milli)
    rc.add_notes_change(changes, notes)
    rc.require_changes(changes)
    with store.transaction():
        fetch_by_id(store, "standard_star_magnitudes", magnitude_id, "standard_magnitude")
        rc.update_row(store, "standard_star_magnitudes", magnitude_id, changes)
        store.audit_action(
            actor,
            "standard_star.magnitude-update",
            str(magnitude_id),
            fields=sorted(changes),
        )
        return _enrich_magnitude(
            fetch_by_id(store, "standard_star_magnitudes", magnitude_id, "standard_magnitude")
        )


def delete_magnitude(store: Store, *, actor: str, magnitude_id: int) -> Row:
    """Remove one catalogue magnitude, audited."""
    actor = vt.require_actor(actor)
    magnitude_id = vn.require_id(magnitude_id, "id")
    with store.transaction():
        row = fetch_by_id(store, "standard_star_magnitudes", magnitude_id, "standard_magnitude")
        store.conn.execute("DELETE FROM standard_star_magnitudes WHERE id = ?", (magnitude_id,))
        store.audit_action(
            actor,
            "standard_star.magnitude-delete",
            str(magnitude_id),
            standard=row["standard_code"],
            filter_name=row["filter_name"],
        )
        return _enrich_magnitude(row)
