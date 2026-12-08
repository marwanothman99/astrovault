"""Multi-messenger headline counts in metrics, health, Prometheus."""

from __future__ import annotations

from astrovault.health import health as health_report
from astrovault.metrics import summary_counts
from astrovault.metrics_prometheus import render_prometheus
from astrovault.store import Store
from tests.test_counterparts import seed_counterpart
from tests.test_skymap_tiles import make_tile


def test_gw_counts_zero_then_seeded(store: Store) -> None:
    empty = summary_counts(store)["gw"]
    assert isinstance(empty, dict)
    assert empty["gw_events"] == 0 and empty["confirmed_counterparts"] == 0
    seed_counterpart(store)
    make_tile(store)
    counts = summary_counts(store)["gw"]
    assert isinstance(counts, dict)
    assert counts["gw_events"] == 1 and counts["candidate_gw_events"] == 1
    assert counts["active_skymap_tiles"] == 1
    assert counts["active_tile_probability_bps"] == 4000
    assert counts["counterpart_candidates"] == 1
    assert counts["candidate_counterparts"] == 1
    entities = health_report(store)["counts"]
    assert isinstance(entities, dict)
    assert entities["gw_events"] == 1 and entities["skymap_tiles"] == 1
    assert entities["counterpart_candidates"] == 1
    text = render_prometheus(store)
    assert "astrovault_gw_gw_events 1" in text
    assert "astrovault_gw_active_tile_probability_bps 4000" in text
