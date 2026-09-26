"""Antennas: declaration, exact units, lifecycle, corrections.

The seed dish is a 25 m alt-az antenna at the frame origin;
tests move it by stating surveyed offsets. Expected values are
hand-computed from the milli-unit definitions, not read back
through the code under test.
"""

from __future__ import annotations

import pytest

from astrovault import radio_antennas
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, factory, make_site, raises_code

make_antenna = factory(
    radio_antennas.create_antenna,
    {
        "code": "ant-1",
        "site_code": "cerro-alto",
        "name": "Dish One",
        "mount": "alt-az",
        "diameter_m": "25",
    },
)


@pytest.fixture()
def radio_store(store: Store) -> Store:
    make_site(store)
    return store


def test_create_antenna_exact_units_and_echoes(radio_store: Store) -> None:
    row = make_antenna(radio_store, east_m="120.5", north_milli_m=-40_000, up_m="3.25")
    assert row["diameter_milli_m"] == 25_000 and row["diameter_m"] == "25"
    assert row["east_milli_m"] == 120_500 and row["east_m"] == "120.5"
    assert row["north_milli_m"] == -40_000 and row["north_m"] == "-40"
    assert row["up_milli_m"] == 3_250 and row["status"] == "operational"
    fetched = radio_antennas.get_antenna(radio_store, "ant-1")
    assert fetched["site_code"] == "cerro-alto" and fetched["mount"] == "alt-az"


def test_create_antenna_defaults_to_frame_origin(radio_store: Store) -> None:
    row = make_antenna(radio_store)
    assert (row["east_milli_m"], row["north_milli_m"], row["up_milli_m"]) == (0, 0, 0)


def test_create_antenna_refusals(radio_store: Store) -> None:
    with raises_code(NotFoundError, "site_not_found", 1):
        make_antenna(radio_store, site_code="nowhere")
    with raises_code(ValidationError, "invalid_choice", 2):
        make_antenna(radio_store, mount="fork")
    with raises_code(ValidationError, "out_of_range", 2):
        make_antenna(radio_store, diameter_m=None, diameter_milli_m=99)
    with raises_code(ValidationError, "ambiguous_quantity", 2):
        make_antenna(radio_store, diameter_milli_m=25_000)
    with raises_code(ValidationError, "unknown_quantity_field", 2):
        make_antenna(radio_store, azimuth_m="10")
    with raises_code(ValidationError, "fractional_milli", 2):
        make_antenna(radio_store, east_m="1.0001")
    make_antenna(radio_store)
    with raises_code(ConflictError, "antenna_exists", 1):
        make_antenna(radio_store)


def test_antenna_lifecycle_and_list_filters(radio_store: Store) -> None:
    make_antenna(radio_store)
    make_antenna(radio_store, "ant-2", name="Dish Two", mount="equatorial")
    moved = radio_antennas.set_antenna_status(
        radio_store, actor=ACTOR, code="ant-1", status="maintenance"
    )
    assert moved["status"] == "maintenance"
    radio_antennas.set_antenna_status(radio_store, actor=ACTOR, code="ant-1", status="offline")
    with raises_code(StateError, "invalid_transition", 1):
        radio_antennas.set_antenna_status(
            radio_store, actor=ACTOR, code="ant-1", status="operational"
        )
    rows, total = radio_antennas.list_antennas(radio_store, mount="equatorial")
    assert total == 1 and rows[0]["code"] == "ant-2"
    rows, total = radio_antennas.list_antennas(radio_store, site_code="cerro-alto")
    assert total == 2


def test_update_antenna_corrections(radio_store: Store) -> None:
    make_antenna(radio_store)
    row = radio_antennas.update_antenna(
        radio_store, actor=ACTOR, code="ant-1", east_m="10", notes="resurveyed"
    )
    assert row["east_milli_m"] == 10_000 and row["notes"] == "resurveyed"
    row = radio_antennas.update_antenna(
        radio_store, actor=ACTOR, code="ant-1", name="Dish Uno", mount="transit"
    )
    assert row["name"] == "Dish Uno" and row["mount"] == "transit"
    with raises_code(ValidationError, "no_changes", 2):
        radio_antennas.update_antenna(radio_store, actor=ACTOR, code="ant-1")
    with raises_code(NotFoundError, "antenna_not_found", 1):
        radio_antennas.update_antenna(radio_store, actor=ACTOR, code="ghost", name="Nope")
