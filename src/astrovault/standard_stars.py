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

The catalogue is a trust registry
--------------------------------
A standard star entry is a claim: this target's magnitudes in
these filters are known well enough to calibrate against. The
status lifecycle carries the trust decision -- candidate while
the claim is being vetted, active while it anchors
calibrations, retired when the star is found variable or the
catalogue is superseded. Retired entries stay readable with
their magnitudes intact, because past calibrations quoted the
offsets they produced and must remain reproducible; retirement
stops future use, it does not rewrite history.

Corrections in place, audited
-----------------------------
Catalogue magnitudes are corrected in place with an audit
entry, unlike measured points whose values never change. The
distinction is principled: a catalogue revision is exactly the
event the audit trail should name, with actor and fields,
while a measurement is a fact about a night that no later
knowledge revises. A target may carry several entries over
time -- a re-vetted candidate beside its retired predecessor --
and the fits read active entries only, so overlapping entries
cannot double-count a star.

One magnitude per filter, stated exactly
---------------------------------------
A standard's catalogue holds at most one magnitude per filter,
enforced by uniqueness, because two values for the same filter
would make every offset ambiguous about which claim it rested
on. Revising the value is an audited correction; adding a
second entry for the same target is how a re-vetted catalogue
coexists with its predecessor. Uncertainty on a catalogue
magnitude is recorded when known and reported beside it, but
the fits weight standards equally through the median -- a
catalogue uncertainty is provenance, not a licence to let one
well-measured standard dominate a night.

Status transitions are guarded
------------------------------
A retired standard cannot return directly to active; it passes
through candidate re-vetting, because the reason for retirement
-- variability, a superseded catalogue -- must be answered
before trust is restored. The transition map in the vocabulary
states this, and the generic mover enforces it.

Catalogue uncertainty is provenance
-----------------------------------
A standard magnitude's uncertainty, when recorded, says how
well the catalogue knows the value. The median fit does not
weight by it, because a night's zero-point should rest on the
ensemble of standards, not on the one with the smallest
claimed error.
"""

from __future__ import annotations

from astrovault import validation_text as vt
from astrovault.errors import conflict
from astrovault.photometry_common import (
    optional_uncertainty,
    parse_magnitude,
    require_filter,
)
from astrovault.registry_list import Page
from astrovault.registry_shapes import child_lister, entity_shapes, inserter
from astrovault.registry_write import (
    add_notes_change,
    apply_notes_update,
    apply_update,
    coded_values,
    delete_id_row,
    fetch_by_id,
    insert_audited_row,
    require_changes,
)
from astrovault.store import Row, Store
from astrovault.validation_numbers import format_milli, require_id
from astrovault.vocab_photometry import (
    PHOTOMETRY_FILTERS,
    STANDARD_STATUSES,
    STANDARD_TRANSITIONS,
)


def _enrich_magnitude(row: Row) -> Row:
    row["magnitude"] = format_milli(int(row["magnitude_milli"]))
    uncertainty = row.get("uncertainty_milli")
    row["uncertainty"] = format_milli(int(uncertainty)) if uncertainty is not None else None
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
    values = coded_values(
        code,
        status=vt.require_choice(status, STANDARD_STATUSES, "status"),
        target_code=target_code,
        notes=vt.optional_text(notes, "notes"),
    )
    with store.transaction():
        store.fetch("targets", target_code, "target")
        return _insert(store, values, actor, target=target_code)


_get, _list, _set_status = entity_shapes(
    "standard_stars",
    "standard_star",
    STANDARD_STATUSES,
    STANDARD_TRANSITIONS,
    ("code", "notes"),
    filters=(("target_code", None),),
    parent=("target_code", "targets", "target"),
)


def get_standard(store: Store, code: str) -> Row:
    """One standard star by code."""
    return _get(store, code)


def list_standards(
    store: Store, page: Page | None = None, **filters: object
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
    add_notes_change(changes, notes)
    require_changes(changes)
    with store.transaction():
        return apply_update(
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


list_magnitudes = child_lister(
    "standard_star_magnitudes",
    "standard_code, filter_name, id",
    (("standard_code", None), ("filter_name", PHOTOMETRY_FILTERS)),
    parent=("standard_code", "standard_stars", "standard_star"),
    enrich=_enrich_magnitude,
)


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
    magnitude_id = require_id(magnitude_id, "id")
    changes: dict[str, object] = {}
    if magnitude is not None or magnitude_milli is not None:
        changes["magnitude_milli"] = parse_magnitude(magnitude, magnitude_milli)
    if uncertainty is not None or uncertainty_milli is not None:
        changes["uncertainty_milli"] = optional_uncertainty(uncertainty, uncertainty_milli)
    return apply_notes_update(
        store,
        actor,
        magnitude_id,
        changes,
        notes,
        table="standard_star_magnitudes",
        label="standard_magnitude",
        action="standard_star.magnitude-update",
        enrich=_enrich_magnitude,
    )


def delete_magnitude(store: Store, *, actor: str, magnitude_id: int) -> Row:
    """Remove one catalogue magnitude, audited."""
    actor = vt.require_actor(actor)
    magnitude_id = require_id(magnitude_id, "id")
    with store.transaction():
        existing = fetch_by_id(
            store, "standard_star_magnitudes", magnitude_id, "standard_magnitude"
        )
        row = delete_id_row(
            store,
            actor,
            magnitude_id,
            table="standard_star_magnitudes",
            label="standard_magnitude",
            action="standard_star.magnitude-delete",
            detail={"standard": existing["standard_code"], "filter_name": existing["filter_name"]},
        )
        return _enrich_magnitude(row)
