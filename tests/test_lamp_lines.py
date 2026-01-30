"""Lamp line catalogue: seeding idempotence and custom-line CRUD.
Catalogue tests assert declared facts -- every lamp type
present, wavelengths inside bounds, intensities normalised --
rather than pinning individual line values, so correcting a
catalogue wavelength does not require editing tests that
never claimed to verify it.  The immutability and shadowing
cases are the behavioural core: reference rows refuse edits,
custom rows may shadow them, and a cited custom line cannot
be deleted out from under a stored fit.
"""

from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.lamp_lines import (
    add_lamp_line,
    delete_lamp_line,
    get_lamp_line,
    list_lamp_lines,
    reference_catalogue,
    seed_reference_lines,
    update_lamp_line,
)
from astrovault.lamp_reference import ASTRO_REFERENCE_LINES, REFERENCE_LINES
from astrovault.store import Store
from astrovault.vocab_spectroscopy import LAMP_TYPES
from tests.conftest import ACTOR, raises_code


def test_reference_catalogue_declared_data_is_consistent() -> None:
    keys = [(t, w, species) for t, w, _i, species in REFERENCE_LINES]
    assert len(keys) == len(set(keys))
    assert {t for t, _w, _i, _s in REFERENCE_LINES} == set(LAMP_TYPES)
    assert all(100_000 <= w <= 100_000_000 for _t, w, _i, _s in REFERENCE_LINES)
    assert all(1 <= i <= 10_000 for _t, _w, i, _s in REFERENCE_LINES)
    astro = {(species, w) for species, w, _i, _k in ASTRO_REFERENCE_LINES}
    assert len(astro) == len(ASTRO_REFERENCE_LINES)
    # H-alpha rest wavelength is the catalogue anchor.
    assert ("H-alpha", 6_562_819) in astro
    catalogue = reference_catalogue("Ne")
    assert catalogue["count"] == sum(1 for line in REFERENCE_LINES if line[0] == "Ne")
    lines = catalogue["lines"]
    assert isinstance(lines, list) and lines[0]["wavelength_angstrom"] == "5400.562"
    assert reference_catalogue()["count"] == len(REFERENCE_LINES)
    with raises_code(ValidationError, "invalid_choice"):
        reference_catalogue("thar")


def test_seed_reference_lines_idempotent(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    neon = sum(1 for line in REFERENCE_LINES if line[0] == "Ne")
    first = seed_reference_lines(store, actor=ACTOR, lamp_type="Ne")
    assert first == {"lamp_type": "Ne", "declared": neon, "inserted": neon, "skipped": 0}
    second = seed_reference_lines(store, actor=ACTOR, lamp_type="Ne")
    assert second["inserted"] == 0 and second["skipped"] == neon
    rest = seed_reference_lines(store, actor=ACTOR)
    assert rest["inserted"] == len(REFERENCE_LINES) - neon
    rows, total = list_lamp_lines(store, source="reference", limit=500)
    assert total == len(REFERENCE_LINES) and len(rows) == total
    assert rows[0]["wavelength_milli_angstrom"] <= rows[-1]["wavelength_milli_angstrom"]


def test_custom_line_crud(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    line = add_lamp_line(
        store,
        actor=ACTOR,
        lamp_type="ThAr",
        wavelength_angstrom="4019.129",
        relative_intensity=5000,
        species="Th I",
    )
    assert line["wavelength_milli_angstrom"] == 4_019_129
    assert line["wavelength_angstrom"] == "4019.129" and line["source"] == "custom"
    line_id = int(line["id"])
    assert get_lamp_line(store, line_id)["species"] == "Th I"
    with raises_code(ConflictError, "lamp_line_exists"):
        add_lamp_line(
            store,
            actor=ACTOR,
            lamp_type="ThAr",
            wavelength_milli_angstrom=4_019_129,
            species="Th I",
        )
    # The same wavelength under another species or type is distinct.
    add_lamp_line(
        store, actor=ACTOR, lamp_type="ThAr", wavelength_angstrom="4019.129", species="Th II"
    )
    updated = update_lamp_line(
        store, actor=ACTOR, line_id=line_id, wavelength_angstrom="4019.130", notes="atlas p.4"
    )
    assert updated["wavelength_milli_angstrom"] == 4_019_130
    with raises_code(ConflictError, "lamp_line_exists"):
        update_lamp_line(
            store,
            actor=ACTOR,
            line_id=line_id,
            species="Th II",
            wavelength_milli_angstrom=4_019_129,
        )
    with raises_code(ValidationError, "no_changes"):
        update_lamp_line(store, actor=ACTOR, line_id=line_id)
    deleted = delete_lamp_line(store, actor=ACTOR, line_id=line_id)
    assert deleted["id"] == line_id
    with raises_code(NotFoundError, "lamp_line_not_found"):
        get_lamp_line(store, line_id)


def test_reference_lines_immutable(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    seed_reference_lines(store, actor=ACTOR, lamp_type="He")
    rows, _total = list_lamp_lines(store, lamp_type="He")
    line_id = int(rows[0]["id"])
    with raises_code(StateError, "lamp_line_reference_immutable"):
        update_lamp_line(store, actor=ACTOR, line_id=line_id, relative_intensity=1)
    with raises_code(StateError, "lamp_line_reference_immutable"):
        delete_lamp_line(store, actor=ACTOR, line_id=line_id)
    # A custom line may shadow a reference wavelength.
    shadow = add_lamp_line(
        store,
        actor=ACTOR,
        lamp_type="He",
        wavelength_milli_angstrom=int(rows[0]["wavelength_milli_angstrom"]),
        species=str(rows[0]["species"]),
    )
    assert shadow["source"] == "custom"


def test_list_lamp_lines_windows_and_filters(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    seed_reference_lines(store, actor=ACTOR)
    rows, total = list_lamp_lines(
        store,
        min_wavelength_milli_angstrom=6_500_000,
        max_wavelength_milli_angstrom=6_600_000,
        limit=500,
    )
    assert total == len(rows) > 0
    assert all(6_500_000 <= int(r["wavelength_milli_angstrom"]) <= 6_600_000 for r in rows)
    rows, total = list_lamp_lines(store, species="Cd I")
    assert total == 8 and all(r["lamp_type"] == "HgCd" for r in rows)
    rows, total = list_lamp_lines(store, lamp_type="Xe", source="custom")
    assert total == 0 and rows == []
    with raises_code(ValidationError, "invalid_choice"):
        list_lamp_lines(store, source="declared")
    with raises_code(ValidationError, "out_of_range"):
        list_lamp_lines(store, min_wavelength_milli_angstrom=1)
    with raises_code(ValidationError, "ambiguous_quantity"):
        add_lamp_line(
            store,
            actor=ACTOR,
            lamp_type="Ne",
            wavelength_angstrom="5852.488",
            wavelength_milli_angstrom=5_852_488,
            species="Ne I",
        )
    with raises_code(ValidationError, "fractional_milli"):
        add_lamp_line(
            store, actor=ACTOR, lamp_type="Ne", wavelength_angstrom="5852.4885", species="Ne I"
        )
