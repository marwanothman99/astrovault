"""Coverage edges: windows, unassignment, mismatched links, updates."""

from __future__ import annotations

from astrovault import (
    counterparts,
    followups,
    gw_campaign_links,
    gw_campaigns,
    gw_events,
    skymap_tiles,
)
from astrovault.errors import ConflictError, StateError, ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, make_telescope, raises_code
from tests.test_counterparts import make_transient, seed_counterpart
from tests.test_gw_campaigns import make_campaign, seed_campaign
from tests.test_gw_events import make_gw_event
from tests.test_runs import book
from tests.test_skymap_tiles import make_tile


def test_campaign_window_lifecycle(store: Store) -> None:
    make_gw_event(store)
    with raises_code(ValidationError, "campaign_window_incomplete", 2):
        make_campaign(store, starts_at="2027-03-01T20:00:00Z")
    row = make_campaign(store, starts_at="2027-03-01T20:00:00Z", ends_at="2027-03-03T20:00:00Z")
    assert row["starts_at"] == "2027-03-01T20:00:00Z"
    row = gw_campaigns.update_campaign(store, actor=ACTOR, code="camp-1", name="Renamed")
    assert row["name"] == "Renamed"
    with raises_code(ValidationError, "ambiguous_quantity", 2):
        gw_campaigns.update_campaign(
            store,
            actor=ACTOR,
            code="camp-1",
            clear_window=True,
            starts_at="2027-03-01T20:00:00Z",
            ends_at="2027-03-03T20:00:00Z",
        )
    row = gw_campaigns.update_campaign(store, actor=ACTOR, code="camp-1", clear_window=True)
    assert row["starts_at"] is None and row["ends_at"] is None
    row = gw_campaigns.update_campaign(
        store,
        actor=ACTOR,
        code="camp-1",
        starts_at="2027-03-02T20:00:00Z",
        ends_at="2027-03-04T20:00:00Z",
    )
    assert row["ends_at"] == "2027-03-04T20:00:00Z"
    rows, total = gw_campaigns.list_campaigns(store, gw_event_code="gw-1")
    assert total == 1 and rows[0]["code"] == "camp-1"


def test_campaign_retracted_event_and_unassign(store: Store, allocation_id: int) -> None:
    seed_campaign(store, allocation_id)
    result = gw_campaigns.unassign_telescope(
        store, actor=ACTOR, code="camp-1", telescope_code="tel-1"
    )
    assert result["assigned"] is False
    with raises_code(StateError, "campaign_telescope_not_assigned", 1):
        gw_campaigns.unassign_telescope(store, actor=ACTOR, code="camp-1", telescope_code="tel-1")
    gw_events.set_gw_event_status(store, actor=ACTOR, code="gw-1", status="retracted")
    with raises_code(StateError, "gw_event_retracted", 1):
        make_campaign(store, "camp-2")


def test_followup_mismatch_refusals(store: Store, allocation_id: int) -> None:
    seed_campaign(store, allocation_id)
    make_transient(store)
    make_telescope(store, "tel-2", name="Second", aperture_m=1.0, focal_ratio=10.0)
    followups.create_followup(
        store,
        actor=ACTOR,
        code="fu-2",
        event_code="tr-1",
        telescope_code="tel-2",
        requested_minutes=60,
        expires_at="2027-03-02T20:00:00Z",
    )
    with raises_code(ConflictError, "campaign_followup_telescope_mismatch", 1):
        gw_campaign_links.link_observation(
            store, actor=ACTOR, code="camp-1", run_code="run-1", followup_code="fu-2"
        )
    # A follow-up that scheduled a different run cannot link this one.
    book(
        store,
        allocation_id,
        "run-2",
        starts_at="2027-03-02T20:00:00Z",
        ends_at="2027-03-02T23:00:00Z",
    )
    followups.create_followup(
        store,
        actor=ACTOR,
        code="fu-1",
        event_code="tr-1",
        telescope_code="tel-1",
        requested_minutes=60,
        expires_at="2027-03-03T20:00:00Z",
    )
    store.conn.execute("UPDATE followup_requests SET run_code = 'run-2' WHERE code = 'fu-1'")
    with raises_code(ConflictError, "campaign_followup_run_mismatch", 1):
        gw_campaign_links.link_observation(
            store, actor=ACTOR, code="camp-1", run_code="run-1", followup_code="fu-1"
        )


def test_counterpart_update_fields(store: Store) -> None:
    seed_counterpart(store)
    row = counterparts.update_counterpart(
        store,
        actor=ACTOR,
        code="cp-1",
        detected_at="2027-03-01T23:00:00Z",
        host_galaxy="NGC 4993 (revised)",
    )
    assert row["host_galaxy"] == "NGC 4993 (revised)"
    assert row["time_delta_minutes"] == 180


def test_superseded_tile_updates_freely(store: Store) -> None:
    make_gw_event(store)
    make_tile(store, status="superseded", probability_percent="90")
    row = skymap_tiles.update_tile(store, actor=ACTOR, code="tile-1", probability_percent="95")
    assert row["probability_bps"] == 9500


def test_plan_skips_covered_tiles_when_target_unreachable(store: Store) -> None:
    from astrovault import skymap_plan
    from tests.test_skymap_plan import AT, seed_plan

    seed_plan(store)
    plan = skymap_plan.tiling_plan(
        store,
        gw_event_code="gw-1",
        telescope_code="tel-1",
        at=AT,
        fov_radius_deg="3",
        target_probability_percent="95",
    )
    assert plan["block_count"] == 2
    assert plan["covered_probability_bps"] == 9000
    assert plan["ok"] is False
