"""Gravitational-wave events: declaration, correction, lifecycle.

The registry refuses a classification sum above certainty, a second
event claiming one external identifier, and unknown quantity
fields; corrections re-validate the merged row; the summary derives
child counts that start at zero on a fresh event.
"""

from __future__ import annotations

from typing import Any

from astrovault import gw_events
from astrovault.errors import ConflictError, StateError, ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, factory, raises_code

make_gw_event = factory(
    gw_events.create_gw_event,
    {
        "code": "gw-1",
        "external_id": "S270301a",
        "detected_at": "2027-03-01T20:00:00Z",
        "false_alarm_rate_per_year": "0.01",
        "network_snr": "12.5",
        "distance_mpc": "40",
        "distance_uncertainty_mpc": "8",
        "prob_bns_percent": "90",
        "prob_terrestrial_percent": "5",
        "has_remnant_percent": "80",
        "localisation_area_sq_deg": "120.5",
    },
)


def test_create_gw_event_echoes_and_derives(store: Store) -> None:
    row = make_gw_event(store)
    assert row["status"] == "candidate"
    assert row["false_alarm_rate_micro_per_year"] == 10_000
    assert row["network_snr_milli"] == 12_500
    assert row["distance_mpc"] == "40"
    assert row["prob_bns_bps"] == 9000
    assert row["unclassified_bps"] == 500
    assert row["astrophysical_bps"] == 9000
    assert row["dominant_classification"] == "bns"
    fetched = gw_events.get_gw_event(store, "gw-1")
    assert fetched["external_id"] == "S270301a"
    rows, total = gw_events.list_gw_events(store)
    assert total == 1 and rows[0]["code"] == "gw-1"


def test_create_refuses_probability_sum_and_duplicate_external(store: Store) -> None:
    with raises_code(ValidationError, "probability_sum_exceeded", 2):
        make_gw_event(store, prob_bbh_percent="20")
    make_gw_event(store)
    with raises_code(ConflictError, "gw_external_id_exists", 1):
        make_gw_event(store, "gw-2")
    with raises_code(ConflictError, "gw_event_exists", 1):
        make_gw_event(store, external_id="S270301b")
    with raises_code(ValidationError, "unknown_quantity_field", 2):
        make_gw_event(store, "gw-3", external_id="S270301c", chirp_mass="1.2")


def test_update_revalidates_merged_probabilities(store: Store) -> None:
    make_gw_event(store)
    row = gw_events.update_gw_event(store, actor=ACTOR, code="gw-1", prob_bns_percent="85")
    assert row["prob_bns_bps"] == 8500 and row["unclassified_bps"] == 1000
    # 85 + 5 terrestrial leaves 10; stating 11 bbh crosses certainty.
    with raises_code(ValidationError, "probability_sum_exceeded", 2):
        gw_events.update_gw_event(store, actor=ACTOR, code="gw-1", prob_bbh_percent="11")
    row = gw_events.update_gw_event(
        store, actor=ACTOR, code="gw-1", detected_at="2027-03-01T20:01:00Z", notes="revised"
    )
    assert row["detected_at"] == "2027-03-01T20:01:00Z"
    with raises_code(ValidationError, "no_changes", 2):
        gw_events.update_gw_event(store, actor=ACTOR, code="gw-1")


def test_update_external_id_collision(store: Store) -> None:
    make_gw_event(store)
    make_gw_event(store, "gw-2", external_id="S270301b")
    with raises_code(ConflictError, "gw_external_id_exists", 1):
        gw_events.update_gw_event(store, actor=ACTOR, code="gw-2", external_id="S270301a")
    row = gw_events.update_gw_event(store, actor=ACTOR, code="gw-2", external_id="S270301b")
    assert row["external_id"] == "S270301b"


def test_status_lifecycle(store: Store) -> None:
    make_gw_event(store)
    row = gw_events.set_gw_event_status(store, actor=ACTOR, code="gw-1", status="confirmed")
    assert row["status"] == "confirmed"
    row = gw_events.set_gw_event_status(store, actor=ACTOR, code="gw-1", status="candidate")
    assert row["status"] == "candidate"
    gw_events.set_gw_event_status(store, actor=ACTOR, code="gw-1", status="retracted")
    with raises_code(StateError, "invalid_transition", 1):
        gw_events.set_gw_event_status(store, actor=ACTOR, code="gw-1", status="confirmed")
    row = gw_events.set_gw_event_status(store, actor=ACTOR, code="gw-1", status="candidate")
    assert row["status"] == "candidate"


def test_summary_counts_start_at_zero(store: Store) -> None:
    make_gw_event(store)
    summary: dict[str, Any] = gw_events.gw_event_summary(store, "gw-1")
    assert summary["tiles"] == 0 and summary["active_tiles"] == 0
    assert summary["tile_probability_bps"] == 0
    assert summary["unmapped_probability_bps"] == 10_000
    assert summary["counterpart_candidates"] == 0
    assert summary["campaigns"] == 0 and summary["active_campaigns"] == 0
    assert summary["gw_event"]["code"] == "gw-1"
