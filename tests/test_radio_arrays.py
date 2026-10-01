"""Arrays and baselines: membership, derived counts, known triangle.

The geometry fixture is a 3-4-5 triangle scaled by a hundred
metres: dishes at the origin, 300 m east, and 400 m north give
baselines of exactly 300, 400, and 500 m, computed by hand
from Pythagoras before any code ran.
"""

from __future__ import annotations

from astrovault import radio_arrays
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.radio_baselines import AntennaPosition, baselines_of, beam_milli_arcsec
from astrovault.store import Store
from tests.conftest import ACTOR, factory, raises_code
from tests.test_radio_antennas import make_antenna

make_array = factory(radio_arrays.create_array, {"code": "array-1", "name": "Compact Array"})


def seed_triangle(store: Store) -> None:
    """Three dishes forming the 300/400/500 m right triangle."""
    make_antenna(store, "ant-a", name="A")
    make_antenna(store, "ant-b", name="B", east_m="300")
    make_antenna(store, "ant-c", name="C", north_m="400")
    make_array(store)
    for code in ("ant-a", "ant-b", "ant-c"):
        radio_arrays.add_antenna(store, actor=ACTOR, code="array-1", antenna_code=code)


def test_baseline_geometry_known_triangle() -> None:
    positions = [
        AntennaPosition("ant-c", "site", "operational", 0, 400_000, 0),
        AntennaPosition("ant-a", "site", "operational", 0, 0, 0),
        AntennaPosition("ant-b", "site", "operational", 300_000, 0, 0),
    ]
    baselines = baselines_of(positions)
    assert [(b.antenna_a, b.antenna_b) for b in baselines] == [
        ("ant-a", "ant-b"),
        ("ant-a", "ant-c"),
        ("ant-b", "ant-c"),
    ]
    assert [b.length_milli_m for b in baselines] == [300_000, 400_000, 500_000]
    hypotenuse = baselines[2]
    assert (hypotenuse.east_milli_m, hypotenuse.north_milli_m) == (-300_000, 400_000)
    assert hypotenuse.length_squared_milli_m2 == 250_000_000_000
    assert baselines_of(positions[:1]) == []
    assert beam_milli_arcsec(0) is None
    # 206265 arcsec / 206265 wavelengths = exactly one arcsecond.
    assert beam_milli_arcsec(206_265) == 1_000


def test_array_summary_derived_counts(radio_store: Store) -> None:
    seed_triangle(radio_store)
    row = radio_arrays.get_array(radio_store, "array-1")
    assert row["antenna_count"] == 3 and row["baseline_count"] == 3
    assert row["operational_antenna_count"] == 3
    assert row["min_baseline_milli_m"] == 300_000 and row["min_baseline_m"] == "300"
    assert row["max_baseline_milli_m"] == 500_000 and row["max_baseline_m"] == "500"
    assert row["site_codes"] == ["cerro-alto"]
    rows, total = radio_arrays.list_arrays(radio_store)
    assert total == 1 and rows[0]["antenna_count"] == 3
    assert rows[0]["baseline_count"] == 3


def test_empty_array_summary(radio_store: Store) -> None:
    row = make_array(radio_store)
    assert row["antenna_count"] == 0 and row["baseline_count"] == 0
    assert row["min_baseline_milli_m"] is None and row["max_baseline_m"] is None


def test_membership_add_remove_and_refusals(radio_store: Store) -> None:
    make_antenna(radio_store)
    make_array(radio_store)
    added = radio_arrays.add_antenna(radio_store, actor=ACTOR, code="array-1", antenna_code="ant-1")
    assert added["antenna_count"] == 1 and added["baseline_count"] == 0
    with raises_code(ConflictError, "array_antenna_exists", 1):
        radio_arrays.add_antenna(radio_store, actor=ACTOR, code="array-1", antenna_code="ant-1")
    with raises_code(NotFoundError, "antenna_not_found", 1):
        radio_arrays.add_antenna(radio_store, actor=ACTOR, code="array-1", antenna_code="ghost")
    with raises_code(NotFoundError, "antenna_array_not_found", 1):
        radio_arrays.add_antenna(radio_store, actor=ACTOR, code="ghost", antenna_code="ant-1")
    members, total = radio_arrays.list_members(radio_store, array_code="array-1")
    assert total == 1 and members[0]["antenna_code"] == "ant-1"
    removed = radio_arrays.remove_antenna(
        radio_store, actor=ACTOR, code="array-1", antenna_code="ant-1"
    )
    assert removed["antenna_count"] == 0
    with raises_code(NotFoundError, "array_antenna_not_found", 1):
        radio_arrays.remove_antenna(radio_store, actor=ACTOR, code="array-1", antenna_code="ant-1")
    with raises_code(NotFoundError, "antenna_array_not_found", 1):
        radio_arrays.list_members(radio_store, array_code="ghost")


def test_array_lifecycle_update_and_baselines_report(radio_store: Store) -> None:
    seed_triangle(radio_store)
    report = radio_arrays.baselines_report(radio_store, "array-1", limit=2, offset=2)
    assert report["total"] == 3 and len(report["rows"]) == 1  # type: ignore[arg-type]
    row = report["rows"][0]  # type: ignore[index]
    assert row["length_m"] == "500" and row["east_milli_m"] == -300_000
    updated = radio_arrays.update_array(
        radio_store, actor=ACTOR, code="array-1", name="Renamed Array"
    )
    assert updated["name"] == "Renamed Array" and updated["baseline_count"] == 3
    with raises_code(ValidationError, "no_changes", 2):
        radio_arrays.update_array(radio_store, actor=ACTOR, code="array-1")
    radio_arrays.set_array_status(radio_store, actor=ACTOR, code="array-1", status="offline")
    with raises_code(StateError, "invalid_transition", 1):
        radio_arrays.set_array_status(
            radio_store, actor=ACTOR, code="array-1", status="operational"
        )
    with raises_code(NotFoundError, "antenna_array_not_found", 1):
        radio_arrays.baselines_report(radio_store, "ghost")
