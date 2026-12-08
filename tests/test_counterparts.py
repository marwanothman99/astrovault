"""Counterpart candidates: links, checklist, score, lifecycle.

The worked vetting example end to end: event at 40 Mpc detected
20:00, candidate detected 22:00 at 20 arcminutes offset, host at
42 Mpc, fading 0.6 magnitudes per day, scores 900.
"""

from __future__ import annotations

from typing import Any

from astrovault import counterparts, gw_events, transients
from astrovault.coordinates import SkyPosition
from astrovault.errors import StateError, ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, make_target, raises_code
from tests.test_gw_events import make_gw_event


def make_transient(store: Store, code: str = "tr-1") -> Any:
    return transients.create_transient(
        store,
        actor=ACTOR,
        code=code,
        source="gravitational-wave",
        discovered_at="2027-03-01T22:00:00Z",
        position=SkyPosition(ra_deg="180", dec_deg="-20"),
        magnitude="18.5",
        uncertainty_arcmin="5",
        classification="kilonova",
    )


def make_counterpart(store: Store, code: str = "cp-1", **overrides: Any) -> Any:
    kwargs: dict[str, Any] = {
        "actor": ACTOR,
        "code": code,
        "gw_event_code": "gw-1",
        "transient_code": "tr-1",
        "detected_at": "2027-03-01T22:00:00Z",
        "offset_arcmin": "20",
        "magnitude": "18.5",
        "host_galaxy": "NGC 4993",
        "host_distance_mpc": "42",
        "fading_mag_per_day": "0.6",
    }
    kwargs.update(overrides)
    return counterparts.create_counterpart(store, **kwargs)


def seed_counterpart(store: Store) -> None:
    make_gw_event(store)
    make_transient(store)
    make_counterpart(store)


def test_create_counterpart_scores_900(store: Store) -> None:
    seed_counterpart(store)
    row = counterparts.get_counterpart(store, "cp-1")
    assert row["status"] == "candidate"
    assert row["vetting_score"] == 900
    assert row["coincident_time"] is True
    assert row["host_distance_consistent"] is True
    assert row["fading"] is True
    assert row["offset_arcmin"] == "20"
    assert row["magnitude"] == "18.5"
    report = counterparts.vetting_report(store, "cp-1")
    assert report["vetting_score"] == 900 and report["ok"] is True
    assert report["time_delta_minutes"] == 120


def test_link_required_and_target_link(store: Store) -> None:
    make_gw_event(store)
    make_target(store)
    with raises_code(ValidationError, "counterpart_link_required", 2):
        make_counterpart(store, transient_code=None)
    row = make_counterpart(store, transient_code=None, target_code="m31")
    assert row["target_code"] == "m31" and row["transient_code"] is None


def test_unmeasured_host_and_fading_score_zero_components(store: Store) -> None:
    make_gw_event(store)
    make_transient(store)
    row = make_counterpart(store, host_distance_mpc=None, fading_mag_per_day=None)
    assert row["host_distance_consistent"] is None
    assert row["fading"] is None
    # Time 300 + offset 150 only.
    assert row["vetting_score"] == 450
    assert counterparts.vetting_report(store, "cp-1")["ok"] is False


def test_update_rescores(store: Store) -> None:
    seed_counterpart(store)
    row = counterparts.update_counterpart(store, actor=ACTOR, code="cp-1", host_distance_mpc="200")
    assert row["host_distance_consistent"] is False
    assert row["distance_points"] == 0
    assert row["vetting_score"] == 600
    row = counterparts.update_counterpart(
        store, actor=ACTOR, code="cp-1", distance_tolerance_bps=10_000
    )
    # Allowance 10000 + 2000 uncertainty bps covers the 40000 bps diff? No:
    # diff is (200-40)/40 = 40000 bps, still outside twice the allowance.
    assert row["distance_points"] == 0


def test_status_lifecycle_and_retracted_guard(store: Store) -> None:
    seed_counterpart(store)
    row = counterparts.set_counterpart_status(store, actor=ACTOR, code="cp-1", status="confirmed")
    assert row["status"] == "confirmed" and row["vetting_score"] == 900
    counterparts.set_counterpart_status(store, actor=ACTOR, code="cp-1", status="rejected")
    assert counterparts.vetting_report(store, "cp-1")["ok"] is False
    counterparts.set_counterpart_status(store, actor=ACTOR, code="cp-1", status="candidate")
    gw_events.set_gw_event_status(store, actor=ACTOR, code="gw-1", status="retracted")
    with raises_code(StateError, "gw_event_retracted", 1):
        counterparts.set_counterpart_status(store, actor=ACTOR, code="cp-1", status="confirmed")
    with raises_code(StateError, "gw_event_retracted", 1):
        make_counterpart(store, "cp-2")


def test_list_counterparts_scored(store: Store) -> None:
    seed_counterpart(store)
    make_counterpart(store, "cp-2", offset_arcmin="300", host_distance_mpc=None)
    rows, total = counterparts.list_counterparts(store, gw_event_code="gw-1")
    assert total == 2
    assert {row["code"]: row["vetting_score"] for row in rows} == {"cp-1": 900, "cp-2": 450}
    rows, total = counterparts.list_counterparts(store, transient_code="tr-1")
    assert total == 2
