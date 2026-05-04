"""Minor planets: the orbital-element catalogue.

One row is one object with Keplerian elements in exact
integers (see ``vocab_minor_planets``), a unique
designation, and a numbered/unnumbered/lost lifecycle.
Elements may be corrected by update -- a better orbit
solution replaces the stated elements, audited with the
changed field names -- because the catalogue's job is the
best current orbit and the audit trail keeps the previous
elements visible. Element fields correct as a set or not
at all: a partial update would mix two orbit solutions
into one row that is neither. Position and ephemeris
reports live in ``minor_planet_ephemeris`` over the pure
mathematics in ``minor_planet_orbits``.
"""

from __future__ import annotations

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_minor_planets as vm
from astrovault.errors import conflict
from astrovault.minor_planet_orbits import OrbitalElements
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.registry_write import add_notes_change, apply_update, coded_values, require_changes
from astrovault.store import Row, Store


def enrich_minor_planet(row: Row) -> Row:
    """Decimal spellings beside the stored exact integers."""
    row["a_au"] = vn.format_milli(int(row["a_milli_au"]))
    row["eccentricity"] = vn.format_micro(int(row["e_micro"]))
    row["i_deg"] = vn.format_milli(int(row["i_milli_deg"]))
    row["node_deg"] = vn.format_milli(int(row["node_milli_deg"]))
    row["peri_deg"] = vn.format_milli(int(row["peri_milli_deg"]))
    row["mean_anomaly_deg"] = vn.format_milli(int(row["mean_anomaly_milli_deg"]))
    row["epoch"] = vn.format_micro(int(row["epoch_micro_year"]))
    row["h_magnitude"] = vn.format_milli(int(row["h_milli"]))
    return row


_insert = inserter("minor_planets", "minor_planet", enrich=enrich_minor_planet)
get_minor_planet, list_minor_planets, set_minor_planet_status = entity_shapes(
    "minor_planets",
    "minor_planet",
    vm.MINOR_PLANET_STATUSES,
    vm.MINOR_PLANET_TRANSITIONS,
    ("code", "name", "designation"),
    enrich=enrich_minor_planet,
)


def elements_of(row: Row) -> OrbitalElements:
    """Stored exact integers as the orbit solver's element set."""
    return OrbitalElements(
        a_milli_au=int(row["a_milli_au"]),
        e_micro=int(row["e_micro"]),
        i_milli_deg=int(row["i_milli_deg"]),
        node_milli_deg=int(row["node_milli_deg"]),
        peri_milli_deg=int(row["peri_milli_deg"]),
        mean_anomaly_milli_deg=int(row["mean_anomaly_milli_deg"]),
        epoch_micro_year=int(row["epoch_micro_year"]),
        h_milli=int(row["h_milli"]),
    )


def _milli(
    text: str | int | None, exact: int | None, field: str, minimum: int, maximum: int
) -> int:
    return vn.parse_exact_bounded(
        text, exact, vn.parse_decimal_milli, field, minimum=minimum, maximum=maximum
    )


def _angle(text: str | int | None, exact: int | None, field: str) -> int:
    return _milli(text, exact, field, vm.MIN_ANGLE_MILLI_DEG, vm.MAX_ANGLE_MILLI_DEG)


def _element_values(
    *,
    semi_major_axis: str | int | None,
    a_milli_au: int | None,
    eccentricity: str | int | None,
    e_micro: int | None,
    inclination: str | int | None,
    i_milli_deg: int | None,
    node: str | int | None,
    node_milli_deg: int | None,
    perihelion: str | int | None,
    peri_milli_deg: int | None,
    mean_anomaly: str | int | None,
    mean_anomaly_milli_deg: int | None,
    epoch: str | int | None,
    epoch_micro_year: int | None,
    h_magnitude: str | int | None,
    h_milli: int | None,
) -> dict[str, object]:
    """All eight elements from decimal-or-exact spellings, bounded."""
    return {
        "a_milli_au": _milli(
            semi_major_axis,
            a_milli_au,
            "semi_major_axis",
            vm.MIN_SEMI_MAJOR_MILLI_AU,
            vm.MAX_SEMI_MAJOR_MILLI_AU,
        ),
        "e_micro": vn.parse_exact_bounded(
            eccentricity,
            e_micro,
            vn.parse_decimal_micro,
            "eccentricity",
            minimum=vm.MIN_ECCENTRICITY_MICRO,
            maximum=vm.MAX_ECCENTRICITY_MICRO,
        ),
        "i_milli_deg": _milli(
            inclination,
            i_milli_deg,
            "inclination",
            vm.MIN_INCLINATION_MILLI_DEG,
            vm.MAX_INCLINATION_MILLI_DEG,
        ),
        "node_milli_deg": _angle(node, node_milli_deg, "node"),
        "peri_milli_deg": _angle(perihelion, peri_milli_deg, "perihelion"),
        "mean_anomaly_milli_deg": _angle(mean_anomaly, mean_anomaly_milli_deg, "mean_anomaly"),
        "epoch_micro_year": vn.parse_exact_bounded(
            epoch,
            epoch_micro_year,
            vn.parse_decimal_micro,
            "epoch",
            minimum=vm.MIN_EPOCH_MICRO_YEAR,
            maximum=vm.MAX_EPOCH_MICRO_YEAR,
        ),
        "h_milli": _milli(h_magnitude, h_milli, "h_magnitude", vm.MIN_H_MILLI, vm.MAX_H_MILLI),
    }


def _require_designation_free(store: Store, designation: str, *, excluding: str | None) -> None:
    row = store.query_one("SELECT code FROM minor_planets WHERE designation = ?", (designation,))
    if row is not None and row["code"] != excluding:
        raise conflict(
            "designation_exists",
            f"designation {designation!r} already belongs to {row['code']}",
        )


def create_minor_planet(
    store: Store,
    *,
    actor: str,
    code: str,
    designation: str,
    name: str = "",
    status: str = "unnumbered",
    notes: str = "",
    semi_major_axis: str | int | None = None,
    a_milli_au: int | None = None,
    eccentricity: str | int | None = None,
    e_micro: int | None = None,
    inclination: str | int | None = None,
    i_milli_deg: int | None = None,
    node: str | int | None = None,
    node_milli_deg: int | None = None,
    perihelion: str | int | None = None,
    peri_milli_deg: int | None = None,
    mean_anomaly: str | int | None = None,
    mean_anomaly_milli_deg: int | None = None,
    epoch: str | int | None = None,
    epoch_micro_year: int | None = None,
    h_magnitude: str | int | None = None,
    h_milli: int | None = None,
) -> Row:
    """Record one minor planet with its orbital elements, audited."""
    actor, code = vt.require_actor_code(actor, code)
    designation = vt.require_text(designation, "designation", max_length=100)
    status = vt.require_choice(status, vm.MINOR_PLANET_STATUSES, "status")
    values = coded_values(
        code,
        status=status,
        designation=designation,
        name=vt.optional_text(name, "name", max_length=200),
        notes=vt.optional_text(notes, "notes"),
        **_element_values(
            semi_major_axis=semi_major_axis,
            a_milli_au=a_milli_au,
            eccentricity=eccentricity,
            e_micro=e_micro,
            inclination=inclination,
            i_milli_deg=i_milli_deg,
            node=node,
            node_milli_deg=node_milli_deg,
            perihelion=perihelion,
            peri_milli_deg=peri_milli_deg,
            mean_anomaly=mean_anomaly,
            mean_anomaly_milli_deg=mean_anomaly_milli_deg,
            epoch=epoch,
            epoch_micro_year=epoch_micro_year,
            h_magnitude=h_magnitude,
            h_milli=h_milli,
        ),
    )
    with store.transaction():
        _require_designation_free(store, designation, excluding=None)
        return _insert(store, values, actor, designation=designation, status=status)


def update_minor_planet(
    store: Store,
    *,
    actor: str,
    code: str,
    designation: str | None = None,
    name: str | None = None,
    notes: str | None = None,
    semi_major_axis: str | int | None = None,
    a_milli_au: int | None = None,
    eccentricity: str | int | None = None,
    e_micro: int | None = None,
    inclination: str | int | None = None,
    i_milli_deg: int | None = None,
    node: str | int | None = None,
    node_milli_deg: int | None = None,
    perihelion: str | int | None = None,
    peri_milli_deg: int | None = None,
    mean_anomaly: str | int | None = None,
    mean_anomaly_milli_deg: int | None = None,
    epoch: str | int | None = None,
    epoch_micro_year: int | None = None,
    h_magnitude: str | int | None = None,
    h_milli: int | None = None,
) -> Row:
    """Correct elements or identity fields; status moves separately.

    Element fields are corrected as a set or not at all: a
    partial element update would mix two orbit solutions into
    one row that is neither.
    """
    actor, code = vt.require_actor_code(actor, code)
    changes: dict[str, object] = {}
    if designation is not None:
        changes["designation"] = vt.require_text(designation, "designation", max_length=100)
    if name is not None:
        changes["name"] = vt.optional_text(name, "name", max_length=200)
    element_inputs = (
        semi_major_axis,
        a_milli_au,
        eccentricity,
        e_micro,
        inclination,
        i_milli_deg,
        node,
        node_milli_deg,
        perihelion,
        peri_milli_deg,
        mean_anomaly,
        mean_anomaly_milli_deg,
        epoch,
        epoch_micro_year,
        h_magnitude,
        h_milli,
    )
    if any(value is not None for value in element_inputs):
        changes.update(
            _element_values(
                semi_major_axis=semi_major_axis,
                a_milli_au=a_milli_au,
                eccentricity=eccentricity,
                e_micro=e_micro,
                inclination=inclination,
                i_milli_deg=i_milli_deg,
                node=node,
                node_milli_deg=node_milli_deg,
                perihelion=perihelion,
                peri_milli_deg=peri_milli_deg,
                mean_anomaly=mean_anomaly,
                mean_anomaly_milli_deg=mean_anomaly_milli_deg,
                epoch=epoch,
                epoch_micro_year=epoch_micro_year,
                h_magnitude=h_magnitude,
                h_milli=h_milli,
            )
        )
    add_notes_change(changes, notes)
    require_changes(changes)
    with store.transaction():
        store.fetch("minor_planets", code, "minor_planet")
        if "designation" in changes:
            _require_designation_free(store, str(changes["designation"]), excluding=code)
        row = apply_update(
            store,
            actor,
            code,
            changes,
            "minor_planet.update",
            {"fields": sorted(changes)},
            table="minor_planets",
            label="minor_planet",
        )
        return enrich_minor_planet(row)
