"""Credible regions: hand-computed prefixes of ranked tiles.

Tiles claiming 40/35/15 percent: the 50 percent region is the
first two tiles (75 percent cumulative), the 90 percent region is
all three (90 exactly). A map claiming less than the threshold
states no region and reports not-ok.
"""

from __future__ import annotations

from astrovault import skymap_coverage, skymap_tiles
from astrovault.coordinates import SkyPosition
from astrovault.store import Store
from tests.conftest import ACTOR
from tests.test_gw_events import make_gw_event
from tests.test_skymap_tiles import make_tile, seed_tiles


def test_credible_regions_hand_computed(store: Store) -> None:
    seed_tiles(store)
    report = skymap_coverage.coverage_report(store, "gw-1")
    assert report["active_tiles"] == 3
    assert report["total_probability_bps"] == 9000
    assert report["unmapped_probability_bps"] == 1000
    credible_50 = report["credible_50"]
    assert credible_50["reached"] is True
    assert credible_50["tiles_needed"] == 2
    assert credible_50["tile_codes"] == ["tile-1", "tile-2"]
    assert credible_50["cumulative_probability_bps"] == 7500
    credible_90 = report["credible_90"]
    assert credible_90["tiles_needed"] == 3
    assert credible_90["cumulative_probability_bps"] == 9000
    assert report["ok"] is True
    records = report["records"]
    assert [record["cumulative_probability_bps"] for record in records] == [4000, 7500, 9000]
    assert [record["rank"] for record in records] == [1, 2, 3]


def test_credible_area_sums_tile_areas(store: Store) -> None:
    seed_tiles(store)
    tiles = skymap_tiles.active_tiles(store, "gw-1")
    region = skymap_coverage.credible_region(tiles, 5000)
    expected = sum(
        int(tile["area_sq_deg_tenths"]) for tile in tiles if tile["code"] in ("tile-1", "tile-2")
    )
    assert region["area_sq_deg_tenths"] == expected


def test_short_map_states_no_90_region(store: Store) -> None:
    make_gw_event(store)
    make_tile(store)
    report = skymap_coverage.coverage_report(store, "gw-1")
    assert report["credible_50"]["reached"] is False
    assert report["credible_50"]["tiles_needed"] is None
    assert report["credible_50"]["tile_codes"] == []
    assert report["credible_50"]["cumulative_probability_bps"] == 4000
    assert report["ok"] is False


def test_equal_mass_tiles_rank_by_code(store: Store) -> None:
    make_gw_event(store)
    make_tile(
        store, "tile-b", position=SkyPosition(ra_deg="12", dec_deg="-20"), probability_percent="30"
    )
    make_tile(store, "tile-a", probability_percent="30")
    report = skymap_coverage.coverage_report(store, "gw-1")
    assert [record["code"] for record in report["records"]] == ["tile-a", "tile-b"]
    assert report["credible_50"]["tile_codes"] == ["tile-a", "tile-b"]


def test_superseded_tiles_leave_the_region(store: Store) -> None:
    seed_tiles(store)
    skymap_tiles.set_tile_status(store, actor=ACTOR, code="tile-1", status="superseded")
    report = skymap_coverage.coverage_report(store, "gw-1")
    assert report["total_probability_bps"] == 5000
    assert report["credible_50"]["tile_codes"] == ["tile-2", "tile-3"]
    assert report["ok"] is False


def test_coverage_report_pages_records(store: Store) -> None:
    seed_tiles(store)
    report = skymap_coverage.coverage_report(store, "gw-1", limit=2, offset=2)
    assert report["total"] == 3
    assert [record["code"] for record in report["records"]] == ["tile-3"]


def test_single_tile_exactly_at_threshold_forms_region(store: Store) -> None:
    make_gw_event(store)
    make_tile(store, probability_percent="50")
    report = skymap_coverage.coverage_report(store, "gw-1")
    assert report["credible_50"]["tiles_needed"] == 1
    assert report["credible_50"]["cumulative_probability_bps"] == 5000
    assert report["credible_50"]["area_sq_deg_tenths"] is not None
    assert report["credible_90"]["area_sq_deg_tenths"] is None
    assert report["unmapped_probability_bps"] == 5000


def test_empty_map_states_full_residual(store: Store) -> None:
    make_gw_event(store)
    report = skymap_coverage.coverage_report(store, "gw-1")
    assert report["active_tiles"] == 0
    assert report["total_probability_bps"] == 0
    assert report["unmapped_probability_bps"] == 10000
    assert report["records"] == []
    assert report["credible_50"]["cumulative_probability_bps"] == 0
    assert report["ok"] is False


def test_crossing_tile_is_included_whole(store: Store) -> None:
    make_gw_event(store)
    make_tile(store, probability_percent="45")
    make_tile(
        store,
        "tile-2",
        position=SkyPosition(ra_deg="12", dec_deg="-21"),
        probability_percent="45",
    )
    region = skymap_coverage.coverage_report(store, "gw-1")["credible_50"]
    assert region["tile_codes"] == ["tile-1", "tile-2"]
    assert region["cumulative_probability_bps"] == 9000
    assert region["threshold_bps"] == 5000
