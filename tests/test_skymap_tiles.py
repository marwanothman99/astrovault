"""Sky-map tiles: probability room, centre uniqueness, lifecycle.

Active tiles may not claim more than certainty between them, on
creation, correction, or reactivation; superseded tiles claim
nothing; a retracted event takes no new tiles.
"""

from __future__ import annotations

from typing import Any

from astrovault import gw_events, skymap_tiles
from astrovault.coordinates import SkyPosition
from astrovault.errors import ConflictError, StateError
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code
from tests.test_gw_events import make_gw_event


def make_tile(store: Store, code: str = "tile-1", **overrides: Any) -> Any:
    kwargs: dict[str, Any] = {
        "actor": ACTOR,
        "code": code,
        "gw_event_code": "gw-1",
        "position": SkyPosition(ra_deg="10", dec_deg="-20"),
        "radius_deg": "1.5",
        "probability_percent": "40",
    }
    kwargs.update(overrides)
    return skymap_tiles.create_tile(store, **kwargs)


def seed_tiles(store: Store, detected_at: str = "2027-03-01T20:00:00Z") -> None:
    """Event gw-1 with three active tiles claiming 40/35/15 percent."""
    make_gw_event(store, detected_at=detected_at)
    make_tile(store)
    make_tile(
        store,
        "tile-2",
        position=SkyPosition(ra_deg="12", dec_deg="-21"),
        radius_deg="2",
        probability_percent="35",
    )
    make_tile(
        store,
        "tile-3",
        position=SkyPosition(ra_deg="14", dec_deg="-19"),
        radius_deg="1",
        probability_percent="15",
    )


def test_create_tile_echoes(store: Store) -> None:
    make_gw_event(store)
    row = make_tile(store)
    assert row["status"] == "active"
    assert row["radius_deg_tenths"] == 15 and row["radius_deg"] == "1.5"
    assert row["probability_bps"] == 4000 and row["probability_percent"] == "40"
    assert row["ra_deg"] == "10" and row["dec_deg"] == "-20"
    rows, total = skymap_tiles.list_tiles(store, gw_event_code="gw-1")
    assert total == 1 and rows[0]["code"] == "tile-1"
    assert [tile["code"] for tile in skymap_tiles.active_tiles(store, "gw-1")] == ["tile-1"]


def test_probability_room_enforced(store: Store) -> None:
    seed_tiles(store)
    with raises_code(ConflictError, "tile_probability_exceeded", 1):
        make_tile(
            store,
            "tile-4",
            position=SkyPosition(ra_deg="16", dec_deg="-20"),
            probability_percent="11",
        )
    row = make_tile(
        store,
        "tile-4",
        position=SkyPosition(ra_deg="16", dec_deg="-20"),
        probability_percent="10",
    )
    assert row["probability_bps"] == 1000


def test_centre_uniqueness_among_active(store: Store) -> None:
    make_gw_event(store)
    make_tile(store)
    with raises_code(ConflictError, "tile_centre_exists", 1):
        make_tile(store, "tile-2", probability_percent="10")
    # A superseded tile may share the centre; it claims nothing.
    row = make_tile(store, "tile-2", probability_percent="10", status="superseded")
    assert row["status"] == "superseded"
    with raises_code(ConflictError, "tile_centre_exists", 1):
        skymap_tiles.set_tile_status(store, actor=ACTOR, code="tile-2", status="active")


def test_supersede_frees_probability_and_reactivation_rechecks(store: Store) -> None:
    seed_tiles(store)
    skymap_tiles.set_tile_status(store, actor=ACTOR, code="tile-1", status="superseded")
    make_tile(
        store,
        "tile-4",
        position=SkyPosition(ra_deg="16", dec_deg="-20"),
        probability_percent="45",
    )
    with raises_code(ConflictError, "tile_probability_exceeded", 1):
        skymap_tiles.set_tile_status(store, actor=ACTOR, code="tile-1", status="active")
    summary = gw_events.gw_event_summary(store, "gw-1")
    assert summary["tiles"] == 4 and summary["active_tiles"] == 3
    assert summary["tile_probability_bps"] == 9500
    assert summary["unmapped_probability_bps"] == 500


def test_update_tile_rechecks_room_and_centre(store: Store) -> None:
    seed_tiles(store)
    row = skymap_tiles.update_tile(store, actor=ACTOR, code="tile-3", probability_percent="20")
    assert row["probability_bps"] == 2000
    with raises_code(ConflictError, "tile_probability_exceeded", 1):
        skymap_tiles.update_tile(store, actor=ACTOR, code="tile-3", probability_percent="26")
    with raises_code(ConflictError, "tile_centre_exists", 1):
        skymap_tiles.update_tile(
            store,
            actor=ACTOR,
            code="tile-3",
            position=SkyPosition(ra_deg="10", dec_deg="-20"),
        )
    row = skymap_tiles.update_tile(
        store, actor=ACTOR, code="tile-3", position=SkyPosition(ra_deg="15", dec_deg="-19")
    )
    assert row["ra_deg"] == "15"


def test_retracted_event_takes_no_tiles(store: Store) -> None:
    make_gw_event(store)
    gw_events.set_gw_event_status(store, actor=ACTOR, code="gw-1", status="retracted")
    with raises_code(StateError, "gw_event_retracted", 1):
        make_tile(store)
