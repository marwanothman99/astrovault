"""Lamp line catalogue: seeded reference lines and custom lines.

Reference lines are seeded from the declared catalogue in
``lamp_reference`` by an explicit, audited command — never by a
migration, because seeding is an operator decision about which
lamp types the network uses, and a database that never runs a
spectrograph should not grow a catalogue it did not ask for.
Seeding is idempotent: lines already present (same lamp type,
wavelength, species, source) are skipped and counted, so the
command is safe to re-run after a catalogue update and reports
exactly what it added.

Reference rows are immutable once seeded. A wavelength solution
citing a reference line must mean the same wavelength next year;
correcting the catalogue means new declared data and a re-seed
that adds the corrected line beside the old, with custom lines
available for an operator's own atlas values. Custom lines are
ordinary editable records — add, correct, delete, all audited —
except that a line a stored fit match cites cannot be deleted,
because the match's provenance would dangle.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_spectroscopy as vs
from astrovault.errors import conflict, state
from astrovault.lamp_reference import REFERENCE_LINES
from astrovault.registry_common import fetch_by_id, insert_audited_row
from astrovault.spectroscopy_common import parse_wavelength
from astrovault.store import Row, Store


def enrich_line(row: Row) -> Row:
    """Decimal angstrom text beside the exact milli-angstrom."""
    row["wavelength_angstrom"] = vn.format_milli(int(row["wavelength_milli_angstrom"]))
    return row


def _line_values(
    *,
    lamp_type: str,
    wavelength_angstrom: str | int | None,
    wavelength_milli_angstrom: int | None,
    relative_intensity: int,
    species: str,
    notes: str,
) -> dict[str, object]:
    return {
        "lamp_type": vt.require_choice(lamp_type, vs.LAMP_TYPES, "lamp_type"),
        "wavelength_milli_angstrom": parse_wavelength(
            wavelength_angstrom, wavelength_milli_angstrom
        ),
        "relative_intensity": vn.require_int(
            relative_intensity,
            "relative_intensity",
            minimum=vs.MIN_RELATIVE_INTENSITY,
            maximum=vs.MAX_RELATIVE_INTENSITY,
        ),
        "species": vt.require_text(species, "species", max_length=100),
        "notes": vt.optional_text(notes, "notes"),
    }


def _duplicate(
    store: Store, values: dict[str, object], source: str, exclude_id: int | None = None
) -> Row | None:
    return store.query_one(
        "SELECT id FROM lamp_lines WHERE lamp_type = ? "
        "AND wavelength_milli_angstrom = ? AND species = ? AND source = ? "
        "AND (? IS NULL OR id != ?)",
        (
            values["lamp_type"],
            values["wavelength_milli_angstrom"],
            values["species"],
            source,
            exclude_id,
            exclude_id,
        ),
    )


def add_lamp_line(
    store: Store,
    *,
    actor: str,
    lamp_type: str,
    wavelength_angstrom: str | int | None = None,
    wavelength_milli_angstrom: int | None = None,
    relative_intensity: int = 1000,
    species: str,
    notes: str = "",
) -> Row:
    """Add one custom catalogue line, audited.

    A custom line may duplicate a reference wavelength (the
    operator's atlas value beside the declared one); duplicating
    another custom line exactly is a conflict.
    """
    actor = vt.require_actor(actor)
    values = _line_values(
        lamp_type=lamp_type,
        wavelength_angstrom=wavelength_angstrom,
        wavelength_milli_angstrom=wavelength_milli_angstrom,
        relative_intensity=relative_intensity,
        species=species,
        notes=notes,
    )
    values["source"] = "custom"
    with store.transaction():
        duplicate = _duplicate(store, values, "custom")
        if duplicate is not None:
            raise conflict(
                "lamp_line_exists",
                f"custom {values['lamp_type']} line {values['species']} at "
                f"{vn.format_milli(int(str(values['wavelength_milli_angstrom'])))} angstrom "
                f"already exists (id {duplicate['id']})",
            )
        row = insert_audited_row(
            store,
            "lamp_lines",
            values,
            actor,
            "lamp-line.add",
            lamp_type=values["lamp_type"],
            wavelength_milli_angstrom=values["wavelength_milli_angstrom"],
            species=values["species"],
        )
        return enrich_line(row)


def get_lamp_line(store: Store, line_id: int) -> Row:
    """One catalogue line by id."""
    return enrich_line(fetch_by_id(store, "lamp_lines", vn.require_id(line_id, "id"), "lamp_line"))


def list_lamp_lines(
    store: Store,
    *,
    lamp_type: str | None = None,
    source: str | None = None,
    species: str | None = None,
    min_wavelength_milli_angstrom: int | None = None,
    max_wavelength_milli_angstrom: int | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    """Paged catalogue lines in wavelength order, filterable.

    The wavelength window is inclusive at both ends, the way an
    operator states a spectrograph's coverage.
    """
    minimum = vn.optional_int(
        min_wavelength_milli_angstrom,
        "min_wavelength_milli_angstrom",
        minimum=vs.MIN_WAVELENGTH_MILLI_ANGSTROM,
        maximum=vs.MAX_WAVELENGTH_MILLI_ANGSTROM,
    )
    maximum = vn.optional_int(
        max_wavelength_milli_angstrom,
        "max_wavelength_milli_angstrom",
        minimum=vs.MIN_WAVELENGTH_MILLI_ANGSTROM,
        maximum=vs.MAX_WAVELENGTH_MILLI_ANGSTROM,
    )
    rows, total = rc.paged_table(
        store,
        "lamp_lines",
        equals={
            "lamp_type": vt.optional_choice(lamp_type, vs.LAMP_TYPES, "lamp_type"),
            "source": vt.optional_choice(source, vs.LAMP_LINE_SOURCES, "source"),
            "species": vt.require_text(species, "species", max_length=100) if species else None,
        },
        where="(:minimum IS NULL OR wavelength_milli_angstrom >= :minimum) "
        "AND (:maximum IS NULL OR wavelength_milli_angstrom <= :maximum)",
        params={"minimum": minimum, "maximum": maximum},
        order_by="wavelength_milli_angstrom, lamp_type, id",
        page=(limit, offset),
    )
    return [enrich_line(row) for row in rows], total


def _require_custom(row: Row, verb: str) -> None:
    if row["source"] != "custom":
        raise state(
            "lamp_line_reference_immutable",
            f"lamp line {row['id']} is a seeded reference line; it cannot be {verb}",
        )


def update_lamp_line(
    store: Store,
    *,
    actor: str,
    line_id: int,
    wavelength_angstrom: str | int | None = None,
    wavelength_milli_angstrom: int | None = None,
    relative_intensity: int | None = None,
    species: str | None = None,
    notes: str | None = None,
) -> Row:
    """Correct a custom line; reference lines are immutable."""
    actor = vt.require_actor(actor)
    line_id = vn.require_id(line_id, "id")
    changes: dict[str, object] = {}
    if wavelength_angstrom is not None or wavelength_milli_angstrom is not None:
        changes["wavelength_milli_angstrom"] = parse_wavelength(
            wavelength_angstrom, wavelength_milli_angstrom
        )
    if relative_intensity is not None:
        changes["relative_intensity"] = vn.require_int(
            relative_intensity,
            "relative_intensity",
            minimum=vs.MIN_RELATIVE_INTENSITY,
            maximum=vs.MAX_RELATIVE_INTENSITY,
        )
    if species is not None:
        changes["species"] = vt.require_text(species, "species", max_length=100)
    rc.add_notes_change(changes, notes)
    rc.require_changes(changes)
    with store.transaction():
        row = fetch_by_id(store, "lamp_lines", line_id, "lamp_line")
        _require_custom(row, "updated")
        merged = {**row, **changes}
        duplicate = _duplicate(store, merged, "custom", exclude_id=line_id)
        if duplicate is not None:
            raise conflict(
                "lamp_line_exists",
                f"another custom line already states {merged['species']} at that "
                f"wavelength for {merged['lamp_type']} (id {duplicate['id']})",
            )
        rc.update_row(store, "lamp_lines", line_id, changes)
        store.audit_action(actor, "lamp-line.update", str(line_id), {"fields": sorted(changes)})
        return enrich_line(fetch_by_id(store, "lamp_lines", line_id, "lamp_line"))


def delete_lamp_line(store: Store, *, actor: str, line_id: int) -> Row:
    """Delete a custom line no stored fit match cites, audited."""
    actor = vt.require_actor(actor)
    line_id = vn.require_id(line_id, "id")
    with store.transaction():
        row = fetch_by_id(store, "lamp_lines", line_id, "lamp_line")
        _require_custom(row, "deleted")
        cited = store.query_one(
            "SELECT COUNT(*) AS n FROM wave_solution_matches WHERE lamp_line_id = ?",
            (line_id,),
        )
        if cited is not None and int(cited["n"]) > 0:
            raise conflict(
                "lamp_line_in_use",
                f"lamp line {line_id} is cited by {cited['n']} wavelength-solution "
                "match(es); it cannot be deleted",
            )
        store.conn.execute("DELETE FROM lamp_lines WHERE id = ?", (line_id,))
        store.audit_action(
            actor,
            "lamp-line.delete",
            str(line_id),
            lamp_type=row["lamp_type"],
            wavelength_milli_angstrom=row["wavelength_milli_angstrom"],
            species=row["species"],
        )
        return enrich_line(row)


def seed_reference_lines(
    store: Store, *, actor: str, lamp_type: str | None = None
) -> dict[str, object]:
    """Seed declared reference lines (one lamp type or all), idempotently.

    Returns inserted/skipped counts; re-running inserts nothing
    and says so, which is a success, not a partial answer.
    """
    actor = vt.require_actor(actor)
    lamp_type = vt.optional_choice(lamp_type, vs.LAMP_TYPES, "lamp_type")
    declared = [line for line in REFERENCE_LINES if lamp_type is None or line[0] == lamp_type]
    inserted = 0
    with store.transaction():
        for line_type, wavelength, intensity, species in declared:
            values: dict[str, object] = {
                "lamp_type": line_type,
                "wavelength_milli_angstrom": wavelength,
                "relative_intensity": intensity,
                "species": species,
                "source": "reference",
                "notes": "declared reference catalogue (standard air wavelength)",
            }
            if _duplicate(store, values, "reference") is None:
                rc.insert_row(store, "lamp_lines", values)
                inserted += 1
        store.audit_action(
            actor,
            "lamp.seed-lines",
            lamp_type or "all",
            inserted=inserted,
            skipped=len(declared) - inserted,
        )
    return {
        "lamp_type": lamp_type,
        "declared": len(declared),
        "inserted": inserted,
        "skipped": len(declared) - inserted,
    }


def reference_catalogue(lamp_type: str | None = None) -> dict[str, object]:
    """The declared reference catalogue itself, without touching a database.

    Lets an operator inspect what seeding would add — wavelengths
    are standard air values, intensities approximate (see
    ``lamp_reference`` for the honesty notes).
    """
    lamp_type = vt.optional_choice(lamp_type, vs.LAMP_TYPES, "lamp_type")
    lines = [
        {
            "lamp_type": line_type,
            "wavelength_milli_angstrom": wavelength,
            "wavelength_angstrom": vn.format_milli(wavelength),
            "relative_intensity": intensity,
            "species": species,
            "source": "reference",
        }
        for line_type, wavelength, intensity, species in REFERENCE_LINES
        if lamp_type is None or line_type == lamp_type
    ]
    return {"lamp_type": lamp_type, "count": len(lines), "lines": lines}
