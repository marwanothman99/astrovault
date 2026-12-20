"""Greedy tiling plans: density order, observable filter, partial.

Hand-computed scenario at Cerro Alto, 2027-03-02T05:00Z (dark,
tiles near RA 180 high): tile-a 30 percent in radius 1 (density
30), tile-c 20 percent in radius 1 (density 20), tile-b 40 percent
in radius 2 (density 10). A 3-degree field pointed at tile-a also
covers tile-b, so the plan is tile-a then tile-c, reaching the
90 percent target in two blocks.
"""

from __future__ import annotations

from typing import Any

from astrovault import skymap_plan
from astrovault.coordinates import SkyPosition
from astrovault.store import Store
from tests.conftest import make_site, make_telescope
from tests.test_gw_events import make_gw_event
from tests.test_skymap_tiles import make_tile

AT = "2027-03-02T05:00:00Z"


def make_plan(store: Store, **overrides: Any) -> Any:
    """The hand-computed scenario's plan, with stated overrides."""
    kwargs: dict[str, Any] = {
        "gw_event_code": "gw-1",
        "telescope_code": "tel-1",
        "at": AT,
        "fov_radius_deg": "3",
    }
    kwargs.update(overrides)
    return skymap_plan.tiling_plan(store, **kwargs)


def seed_plan(store: Store) -> None:
    make_site(store)
    make_telescope(store)
    make_gw_event(store)
    make_tile(
        store,
        "tile-a",
        position=SkyPosition(ra_deg="180", dec_deg="-20"),
        radius_deg="1",
        probability_percent="30",
    )
    make_tile(
        store,
        "tile-b",
        position=SkyPosition(ra_deg="182", dec_deg="-20"),
        radius_deg="2",
        probability_percent="40",
    )
    make_tile(
        store,
        "tile-c",
        position=SkyPosition(ra_deg="190", dec_deg="-20"),
        radius_deg="1",
        probability_percent="20",
    )


def test_greedy_density_plan_reaches_target(store: Store) -> None:
    seed_plan(store)
    plan = make_plan(store)
    assert plan["dark"] is True
    assert [block["tile_code"] for block in plan["blocks"]] == ["tile-a", "tile-c"]
    first, second = plan["blocks"]
    assert first["covered_tile_codes"] == ["tile-a", "tile-b"]
    assert first["block_probability_bps"] == 7000
    assert second["cumulative_probability_bps"] == 9000
    assert plan["covered_probability_bps"] == 9000
    assert plan["uncovered_remainder_bps"] == 1000
    assert plan["uncovered_tile_probability_bps"] == 0
    assert plan["total_minutes"] == 60
    assert first["starts_at"] == AT
    assert second["starts_at"] == "2027-03-02T05:30:00Z"
    assert plan["ok"] is True


def test_plan_is_deterministic(store: Store) -> None:
    seed_plan(store)
    assert make_plan(store) == make_plan(store)


def test_block_budget_leaves_partial_plan(store: Store) -> None:
    seed_plan(store)
    plan = make_plan(store, max_blocks=1, block_minutes=45)
    assert plan["block_count"] == 1
    assert plan["covered_probability_bps"] == 7000
    assert plan["uncovered_remainder_bps"] == 3000
    assert plan["total_minutes"] == 45
    assert plan["ok"] is False


def test_daytime_plan_rejects_every_tile(store: Store) -> None:
    seed_plan(store)
    plan = make_plan(store, at="2027-03-02T17:00:00Z")
    assert plan["dark"] is False
    assert plan["blocks"] == []
    assert plan["covered_probability_bps"] == 0
    assert plan["unobservable_probability_bps"] == 9000
    assert {item["reason"] for item in plan["rejected_tiles"]} == {"not_dark"}
    assert plan["ok"] is False


def test_min_altitude_filter(store: Store) -> None:
    seed_plan(store)
    plan = make_plan(store, min_altitude_deg="85")
    assert plan["blocks"] == []
    assert {item["reason"] for item in plan["rejected_tiles"]} == {"below_min_altitude"}


def test_lower_target_stops_early(store: Store) -> None:
    seed_plan(store)
    plan = make_plan(store, target_probability_percent="50")
    assert plan["block_count"] == 1
    assert plan["ok"] is True


def test_plan_exact_unit_spellings_match_decimal(store: Store) -> None:
    seed_plan(store)
    exact = make_plan(
        store,
        fov_radius_deg=None,
        fov_radius_deg_tenths=30,
        target_probability_bps=9000,
        min_altitude_deg_tenths=200,
    )
    assert exact["covered_probability_bps"] == make_plan(store)["covered_probability_bps"]
    assert [block["tile_code"] for block in exact["blocks"]] == ["tile-a", "tile-c"]
    assert exact["fov_radius_deg_tenths"] == 30


def test_plan_block_windows_are_sequential(store: Store) -> None:
    seed_plan(store)
    plan = make_plan(store, block_minutes=20)
    first, second = plan["blocks"]
    assert first["ends_at"] == second["starts_at"]
    assert second["ends_at"] == "2027-03-02T05:40:00Z"
    assert [block["sequence"] for block in plan["blocks"]] == [1, 2]
    assert plan["total_minutes"] == 40


def test_plan_reports_observable_and_rejected_mass(store: Store) -> None:
    seed_plan(store)
    plan = make_plan(store, min_altitude_deg="85")
    assert plan["observable_probability_bps"] == 0
    assert plan["unobservable_probability_bps"] == 9000
    assert plan["uncovered_tile_probability_bps"] == 9000
    assert plan["uncovered_remainder_bps"] == 10000
    assert len(plan["rejected_tiles"]) == 3
