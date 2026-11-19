"""Follow-up campaigns: assignment, linking, coverage, latency.

Scenario: event detected 19:00, tiles claiming 40/35/15 percent,
campaign target 90 percent, tel-1 assigned, run-1 linked naming
tile-1 and completed -- covered 40 percent, latency 60 minutes,
not ok. A second completed run whose planned target sits at
tile-2's centre covers tile-2 by the documented approximation.
"""

from __future__ import annotations

from typing import Any

from astrovault import followups, gw_campaign_coverage, gw_campaign_links, gw_campaigns
from astrovault.errors import ConflictError, StateError
from astrovault.run_lifecycle import complete_run, start_run
from astrovault.run_targets import add_run_target
from astrovault.store import Store
from tests.conftest import ACTOR, make_target, raises_code
from tests.test_counterparts import make_transient
from tests.test_gw_events import make_gw_event
from tests.test_runs import book
from tests.test_skymap_tiles import make_tile


def make_campaign(store: Store, code: str = "camp-1", **overrides: Any) -> Any:
    kwargs: dict[str, Any] = {
        "actor": ACTOR,
        "code": code,
        "gw_event_code": "gw-1",
        "name": "First night response",
    }
    kwargs.update(overrides)
    return gw_campaigns.create_campaign(store, **kwargs)


def seed_campaign(store: Store, allocation_id: int) -> None:
    make_gw_event(store, detected_at="2027-03-01T19:00:00Z")
    make_tile(store)
    from astrovault.coordinates import SkyPosition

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
    make_campaign(store)
    gw_campaigns.assign_telescope(store, actor=ACTOR, code="camp-1", telescope_code="tel-1")
    book(store, allocation_id)


def test_campaign_defaults_and_assignment(store: Store, allocation_id: int) -> None:
    seed_campaign(store, allocation_id)
    campaign = gw_campaigns.get_campaign(store, "camp-1")
    assert campaign["status"] == "planned"
    assert campaign["target_probability_bps"] == 9000
    assert campaign["target_probability_percent"] == "90"
    rows, total = gw_campaigns.list_campaign_telescopes(store, "camp-1")
    assert total == 1 and rows[0]["telescope_code"] == "tel-1"
    with raises_code(ConflictError, "campaign_telescope_assigned", 1):
        gw_campaigns.assign_telescope(store, actor=ACTOR, code="camp-1", telescope_code="tel-1")


def test_coverage_and_latency_from_completed_named_tile(store: Store, allocation_id: int) -> None:
    seed_campaign(store, allocation_id)
    gw_campaign_links.link_observation(
        store, actor=ACTOR, code="camp-1", run_code="run-1", tile_code="tile-1"
    )
    report = gw_campaign_coverage.campaign_coverage(store, "camp-1")
    # Scheduled only: no coverage, no observed latency yet.
    assert report["covered_probability_bps"] == 0
    assert report["latency_minutes"] is None
    assert report["scheduled_latency_minutes"] == 60
    start_run(store, actor=ACTOR, code="run-1")
    complete_run(store, actor=ACTOR, code="run-1")
    report = gw_campaign_coverage.campaign_coverage(store, "camp-1")
    assert report["covered_probability_bps"] == 4000
    assert report["covered_tile_codes"] == ["tile-1"]
    assert report["uncovered_remainder_bps"] == 6000
    assert report["latency_minutes"] == 60
    assert report["first_observation_at"] == "2027-03-01T20:00:00Z"
    assert report["completed_runs"] == 1
    assert report["ok"] is False


def test_inferred_coverage_from_run_target(store: Store, allocation_id: int) -> None:
    seed_campaign(store, allocation_id)
    make_target(
        store,
        "field-2",
        name="Tile two field",
        object_type="galaxy",
        ra_deg=12.0,
        dec_deg=-21.0,
        ra_sexagesimal=None,
        dec_sexagesimal=None,
    )
    add_run_target(
        store, actor=ACTOR, run_code="run-1", target_code="field-2", sequence=1, planned_minutes=60
    )
    gw_campaign_links.link_observation(store, actor=ACTOR, code="camp-1", run_code="run-1")
    start_run(store, actor=ACTOR, code="run-1")
    complete_run(store, actor=ACTOR, code="run-1")
    report = gw_campaign_coverage.campaign_coverage(store, "camp-1")
    assert report["covered_tile_codes"] == ["tile-2"]
    assert report["covered_probability_bps"] == 3500


def test_followup_link_integration(store: Store, allocation_id: int) -> None:
    seed_campaign(store, allocation_id)
    make_transient(store)
    followups.create_followup(
        store,
        actor=ACTOR,
        code="fu-1",
        event_code="tr-1",
        telescope_code="tel-1",
        requested_minutes=60,
        expires_at="2027-03-02T20:00:00Z",
    )
    row = gw_campaign_links.link_observation(
        store, actor=ACTOR, code="camp-1", run_code="run-1", followup_code="fu-1"
    )
    assert row["followup_code"] == "fu-1"
    report = gw_campaign_coverage.campaign_coverage(store, "camp-1")
    assert report["followup_links"] == 1
    rows, total = gw_campaign_links.list_observations(store, "camp-1")
    assert total == 1 and rows[0]["run_status"] == "scheduled"


def test_link_refusals(store: Store, allocation_id: int) -> None:
    seed_campaign(store, allocation_id)
    make_campaign(store, "camp-2")
    with raises_code(StateError, "campaign_telescope_not_assigned", 1):
        gw_campaign_links.link_observation(store, actor=ACTOR, code="camp-2", run_code="run-1")
    gw_campaign_links.link_observation(
        store, actor=ACTOR, code="camp-1", run_code="run-1", tile_code="tile-1"
    )
    gw_campaigns.assign_telescope(store, actor=ACTOR, code="camp-2", telescope_code="tel-1")
    with raises_code(ConflictError, "campaign_run_linked", 1):
        gw_campaign_links.link_observation(store, actor=ACTOR, code="camp-2", run_code="run-1")
    with raises_code(StateError, "campaign_telescope_has_runs", 1):
        gw_campaigns.unassign_telescope(store, actor=ACTOR, code="camp-1", telescope_code="tel-1")


def test_tile_event_mismatch_refused(store: Store, allocation_id: int) -> None:
    seed_campaign(store, allocation_id)
    make_gw_event(store, "gw-2", external_id="S270301b")
    make_tile(store, "tile-x", gw_event_code="gw-2", probability_percent="10")
    with raises_code(ConflictError, "campaign_tile_event_mismatch", 1):
        gw_campaign_links.link_observation(
            store, actor=ACTOR, code="camp-1", run_code="run-1", tile_code="tile-x"
        )


def test_campaign_lifecycle_and_closed_refusals(store: Store, allocation_id: int) -> None:
    seed_campaign(store, allocation_id)
    gw_campaigns.set_campaign_status(store, actor=ACTOR, code="camp-1", status="active")
    gw_campaigns.set_campaign_status(store, actor=ACTOR, code="camp-1", status="completed")
    with raises_code(StateError, "gw_campaign_closed", 1):
        gw_campaign_links.link_observation(store, actor=ACTOR, code="camp-1", run_code="run-1")
    row = gw_campaigns.update_campaign(
        store, actor=ACTOR, code="camp-1", target_probability_percent="50"
    )
    assert row["target_probability_bps"] == 5000
