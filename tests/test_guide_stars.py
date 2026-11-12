"""Guide stars: natural/laser declaration shapes, lifecycle, detail.

Natural star ngs-1 links target m31 at magnitude 8.25; laser lgs-1
serves ao-1 at 22.5 W on the default sodium wavelength. Kind-field
refusals assert the two shapes cannot bleed into each other.

Kind-shape refusals are asserted by error code, not message text,
because the code is the contract scripts branch on. The natural
star's target is a catalogue entry seeded through the public domain
functions, so these tests also exercise the target registry's
continued good behaviour under the new foreign key.

Detail tests assert nulls for the natural star's laser fields, not
missing keys, pinning the single-shape payload contract that
consumers rely on.

Search and status-filter tests cover the everyday console
question: which guide stars are available tonight.
"""

from __future__ import annotations

from astrovault import guide_stars
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.registry_list import Page
from astrovault.store import Store
from tests.conftest import ACTOR, factory, make_target, raises_code
from tests.test_ao_systems import seed_ao

make_natural = factory(
    guide_stars.create_guide_star,
    {
        "code": "ngs-1",
        "kind": "natural",
        "name": "Guide One",
        "target_code": "m31",
        "magnitude": "8.25",
    },
)

make_laser = factory(
    guide_stars.create_guide_star,
    {
        "code": "lgs-1",
        "kind": "laser",
        "name": "Sodium Laser",
        "ao_system_code": "ao-1",
        "power_w": "22.5",
    },
)


def seed_guide_stars(store: Store) -> None:
    seed_ao(store)
    make_target(store)
    make_natural(store)
    make_laser(store)


def test_create_natural_and_laser(store: Store) -> None:
    seed_ao(store)
    make_target(store)
    natural = make_natural(store)
    assert natural["magnitude_milli"] == 8250 and natural["magnitude"] == "8.25"
    assert natural["laser_power_tenths_w"] is None and natural["wavelength_nm"] is None
    laser = make_laser(store)
    assert laser["laser_power_tenths_w"] == 225 and laser["laser_power_w"] == "22.5"
    assert laser["wavelength_nm"] == 589 and laser["magnitude_milli"] is None
    rayleigh = make_laser(store, "lgs-2", power_w=None, power_tenths_w=100, wavelength_nm=532)
    assert rayleigh["wavelength_nm"] == 532 and rayleigh["laser_power_w"] == "10"


def test_create_guide_star_refusals(store: Store) -> None:
    seed_guide_stars(store)
    with raises_code(ConflictError, "guide_star_target_exists", 1):
        make_natural(store, "ngs-2")
    with raises_code(ValidationError, "guide_star_kind_fields", 2):
        make_natural(store, "ngs-2", target_code="other", power_w="10")
    with raises_code(ValidationError, "guide_star_kind_fields", 2):
        make_natural(store, "ngs-2", ao_system_code="ao-1")
    with raises_code(ValidationError, "guide_star_kind_fields", 2):
        make_laser(store, "lgs-2", magnitude="9")
    with raises_code(ValidationError, "guide_star_kind_fields", 2):
        make_laser(store, "lgs-2", target_code="m31")
    with raises_code(ValidationError, "blank_field", 2):
        make_natural(store, "ngs-2", target_code=None)
    with raises_code(ValidationError, "blank_field", 2):
        make_laser(store, "lgs-2", ao_system_code=None)
    with raises_code(NotFoundError, "target_not_found", 1):
        make_natural(store, "ngs-2", target_code="ghost")
    with raises_code(NotFoundError, "ao_system_not_found", 1):
        make_laser(store, "lgs-2", ao_system_code="ghost")
    with raises_code(ValidationError, "out_of_range", 2):
        make_laser(store, "lgs-2", wavelength_nm=100)
    with raises_code(ValidationError, "invalid_choice", 2):
        make_laser(store, "lgs-2", kind="beacon")


def test_guide_star_lifecycle_list_update(store: Store) -> None:
    seed_guide_stars(store)
    guide_stars.set_guide_star_status(store, actor=ACTOR, code="ngs-1", status="maintenance")
    guide_stars.set_guide_star_status(store, actor=ACTOR, code="ngs-1", status="offline")
    with raises_code(StateError, "invalid_transition", 1):
        guide_stars.set_guide_star_status(store, actor=ACTOR, code="ngs-1", status="operational")
    rows, total = guide_stars.list_guide_stars(store, kind="laser")
    assert total == 1 and rows[0]["code"] == "lgs-1"
    rows, total = guide_stars.list_guide_stars(store, ao_system_code="ao-1")
    assert total == 1
    row = guide_stars.update_guide_star(store, actor=ACTOR, code="ngs-1", magnitude="8.5")
    assert row["magnitude_milli"] == 8500
    row = guide_stars.update_guide_star(
        store, actor=ACTOR, code="lgs-1", power_w="25", wavelength_nm=589, notes="new head"
    )
    assert row["laser_power_tenths_w"] == 250 and row["notes"] == "new head"
    with raises_code(ValidationError, "guide_star_kind_fields", 2):
        guide_stars.update_guide_star(store, actor=ACTOR, code="ngs-1", power_w="10")
    with raises_code(ValidationError, "guide_star_kind_fields", 2):
        guide_stars.update_guide_star(store, actor=ACTOR, code="lgs-1", magnitude="9")
    with raises_code(ValidationError, "no_changes", 2):
        guide_stars.update_guide_star(store, actor=ACTOR, code="lgs-1")
    with raises_code(NotFoundError, "guide_star_not_found", 1):
        guide_stars.update_guide_star(store, actor=ACTOR, code="ghost", name="Nope")


def test_guide_star_detail_derived_fields(store: Store) -> None:
    seed_guide_stars(store)
    laser = guide_stars.guide_star_detail(store, "lgs-1")
    assert laser["shutter_state"] == "closed"
    assert laser["propagation_minutes"] == 0 and laser["propagation_sessions"] == 0
    natural = guide_stars.guide_star_detail(store, "ngs-1")
    assert natural["shutter_state"] is None and natural["propagation_minutes"] is None


def test_guide_star_search_and_status_filter(store: Store) -> None:
    seed_guide_stars(store)
    make_laser(store, code="lgs-2", name="Rayleigh Laser", wavelength_nm=532)
    rows, total = guide_stars.list_guide_stars(store, page=Page(search="rayleigh"))
    assert total == 1 and rows[0]["wavelength_nm"] == 532
    rows, total = guide_stars.list_guide_stars(
        store, kind="natural", page=Page(status="operational")
    )
    assert total == 1 and rows[0]["target_code"] == "m31"
    guide_stars.set_guide_star_status(store, actor=ACTOR, code="lgs-2", status="maintenance")
    rows, total = guide_stars.list_guide_stars(store, page=Page(status="maintenance"))
    assert total == 1 and rows[0]["code"] == "lgs-2"
    detail = guide_stars.guide_star_detail(store, "lgs-2")
    assert detail["laser_power_tenths_w"] == 225
    assert detail["laser_power_w"] == "22.5"
