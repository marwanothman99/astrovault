"""Transit observability, observations, O-C, and refinement.

The seeded candidate transits at 04:00 UTC every other cycle in
full darkness with the target near culmination (coverage 10000
bps), and at 16:00 UTC in daylight below the horizon on the
intervening cycles. A 720-minute duration centred at 04:00 UTC
spans 22:00-10:00, of which the dark, above-limit overlap is
511.489 minutes: 511489*10000//720000 = 7104 bps.

Refinement known line: centres at cycles 0, 10, 20 observed
exactly on epoch+2000 micro-days with period 2500001 micro-days
fit slope 2500001 and intercept epoch+2000 with zero RMS.
"""

from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

from astrovault import sites, targets, transit_observability as observability
from astrovault import transit_observations as observations
from astrovault import transit_refinement as refinement
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.schema import LATEST_VERSION
from astrovault.store import Store
from astrovault.transit_ephemeris import datetime_to_micro_days
from tests.conftest import ACTOR, raises_code, store_at_latest, store_at_schema, table_names
from tests.exoplanet_seed import EPOCH_MICRO, make_candidate, seed_candidate, seed_network


def record(store: Store, cycle: int, centre_micro: int, **overrides: object) -> dict:
    values: dict[str, object] = {
        "candidate_code": "hd1-b",
        "cycle_number": cycle,
        "observed_centre_micro_days": centre_micro,
        "observer_code": "pi-1",
    }
    values.update(overrides)
    return observations.record_transit_observation(store, actor=ACTOR, **values)  # type: ignore[arg-type]


def test_observable_transits_ranked_by_coverage(store: Store) -> None:
    seed_candidate(store)
    payload = observability.observable_transits(
        store, "hd1-b", site_code="cerro-alto", from_date="2027-03-01", to_date="2027-03-11"
    )
    assert payload["predicted_total"] == 5 and payload["total"] == 3
    records = payload["records"]
    assert isinstance(records, list)
    assert [row["cycle"] for row in records] == [0, 2, 4]
    assert all(row["coverage_bps"] == 10_000 for row in records)
    assert records[0]["observable_milli_minutes"] == 180_000
    assert records[0]["altitude_at_centre_deg"] > 89.0
    assert records[0]["sun_altitude_at_centre_deg"] < -49.0
    everything = observability.observable_transits(
        store,
        "hd1-b",
        site_code="cerro-alto",
        from_date="2027-03-01",
        to_date="2027-03-11",
        min_coverage_bps=0,
    )
    assert everything["total"] == 5
    daylight = everything["records"][-1]  # type: ignore[index]
    assert daylight["coverage_bps"] == 0 and daylight["observable"] is False
    assert daylight["reasons"] == ["not_dark_during_transit", "below_altitude_limit"]


def test_observable_partial_coverage_and_altitude_limit(store: Store) -> None:
    seed_candidate(store, duration_minutes=720)
    payload = observability.observable_transits(
        store, "hd1-b", site_code="cerro-alto", from_date="2027-03-01", to_date="2027-03-01"
    )
    record_row = payload["records"][0]  # type: ignore[index]
    assert record_row["coverage_bps"] == 7104
    assert record_row["observable_milli_minutes"] == 511_489
    floored = observability.observable_transits(
        store,
        "hd1-b",
        site_code="cerro-alto",
        from_date="2027-03-01",
        to_date="2027-03-01",
        min_coverage_bps=7105,
    )
    assert floored["total"] == 0 and floored["predicted_total"] == 1
    zenith_only = observability.observable_transits(
        store,
        "hd1-b",
        site_code="cerro-alto",
        from_date="2027-03-01",
        to_date="2027-03-01",
        min_altitude_deg=89.9,
        min_coverage_bps=0,
    )
    assert zenith_only["records"][0]["coverage_bps"] < 7104  # type: ignore[index]


def test_observable_never_above_and_circumpolar(store: Store) -> None:
    candidate = seed_candidate(store)
    targets.create_target(
        store,
        actor=ACTOR,
        code="north-1",
        name="North",
        object_type="star",
        ra_deg=148.0,
        dec_deg=85.0,
    )
    make_candidate(store, "north-b", target_code="north-1")
    payload = observability.observable_transits(
        store,
        "north-b",
        site_code="cerro-alto",
        from_date="2027-03-01",
        to_date="2027-03-01",
        min_coverage_bps=0,
    )
    assert payload["records"][0]["reasons"] == ["below_altitude_limit"]  # type: ignore[index]
    # Polar site in June: target circumpolar above the limit, all dark.
    june = dict(candidate)
    june["epoch_micro_days"] = datetime_to_micro_days(datetime(2027, 6, 1, 4, tzinfo=timezone.utc))
    row = observability.transit_coverage(
        june,
        {"code": "hd1", "ra_deg": 148.0, "dec_deg": -80.0},
        {"code": "pole", "latitude_deg": -80.0, "longitude_deg": 0.0},
        0,
        20.0,
    )
    assert row["coverage_bps"] == 10_000 and row["reasons"] == []


def test_observable_refusals_and_scan_cap(store: Store) -> None:
    seed_candidate(store, period_days="0.01", duration_minutes=60)
    payload = observability.observable_transits(
        store, "hd1-b", site_code="cerro-alto", from_date="2027-03-01", to_date="2027-03-31"
    )
    assert payload["predicted_total"] > 2000
    assert payload["scanned_total"] == 2000 and payload["truncated"] is True
    assert payload["ok"] is False
    with raises_code(ValidationError, "range_too_large"):
        observability.observable_transits(
            store,
            "hd1-b",
            site_code="cerro-alto",
            from_date="2027-01-01",
            to_date="2028-01-02",
        )
    with raises_code(NotFoundError, "site_not_found"):
        observability.observable_transits(
            store,
            "hd1-b",
            site_code="ghost-1",
            from_date="2027-03-01",
            to_date="2027-03-02",
        )
    with raises_code(ValidationError, "out_of_range"):
        observability.observable_transits(
            store,
            "hd1-b",
            site_code="cerro-alto",
            from_date="2027-03-01",
            to_date="2027-03-02",
            min_altitude_deg=91.0,
        )
    sites.set_site_status(store, actor=ACTOR, code="cerro-alto", status="maintenance")
    sites.set_site_status(store, actor=ACTOR, code="cerro-alto", status="decommissioned")
    with raises_code(StateError, "site_decommissioned"):
        observability.observable_transits(
            store,
            "hd1-b",
            site_code="cerro-alto",
            from_date="2027-03-01",
            to_date="2027-03-02",
        )


def test_record_observation_offset_exact(store: Store) -> None:
    seed_candidate(store)
    # 2500 micro-days late is 2500*36/25 = 3600 milli-minutes.
    row = record(store, 0, EPOCH_MICRO + 2500, depth_measured_ppm=9_800)
    assert row["centre_offset_milli_minutes"] == 3600
    assert row["centre_offset_minutes"] == "3.6"
    assert row["oc_milli_minutes"] == 3600
    assert row["predicted_centre_micro_days"] == EPOCH_MICRO
    early = record(store, 1, EPOCH_MICRO + 2_500_000 - 1250, status="partial")
    assert early["centre_offset_milli_minutes"] == -1800
    fetched = observations.get_transit_observation(store, int(row["id"]))
    assert fetched["depth_measured_ppm"] == 9_800
    rows, total = observations.list_transit_observations(store, candidate_code="hd1-b")
    assert total == 2 and [item["cycle_number"] for item in rows] == [0, 1]
    rows, total = observations.list_transit_observations(store, status="partial")
    assert total == 1 and rows[0]["status"] == "partial"


def test_record_observation_refusals(store: Store) -> None:
    seed_candidate(store)
    record(store, 0, EPOCH_MICRO)
    with raises_code(ConflictError, "transit_observation_exists"):
        record(store, 0, EPOCH_MICRO)
    with raises_code(StateError, "centre_outside_cycle"):
        record(store, 0, EPOCH_MICRO + 1_250_001)
    with raises_code(NotFoundError, "candidate_not_found"):
        record(store, 0, EPOCH_MICRO, candidate_code="ghost-b")
    with raises_code(NotFoundError, "investigator_not_found"):
        record(store, 2, EPOCH_MICRO + 5_000_000, observer_code="ghost-1")
    with raises_code(NotFoundError, "run_not_found"):
        record(store, 2, EPOCH_MICRO + 5_000_000, run_code="run-9")
    with raises_code(ValidationError, "invalid_choice"):
        record(store, 2, EPOCH_MICRO + 5_000_000, status="maybe")
    with raises_code(ValidationError, "out_of_range"):
        record(store, 2, EPOCH_MICRO + 5_000_000, depth_measured_ppm=-1)
    with raises_code(NotFoundError, "transit_observation_not_found"):
        observations.get_transit_observation(store, 999)
    with raises_code(NotFoundError, "candidate_not_found"):
        observations.list_transit_observations(store, candidate_code="ghost-b")


def test_oc_report_summary_hand_computed(store: Store) -> None:
    seed_candidate(store)
    record(store, 0, EPOCH_MICRO + 2500)  # +3600 milli-minutes
    record(store, 2, EPOCH_MICRO + 5_000_000 - 2500)  # -3600
    record(store, 4, EPOCH_MICRO + 10_000_000, status="not-detected")
    payload = observations.oc_report(store, "hd1-b")
    summary = payload["summary"]
    assert isinstance(summary, dict)
    assert summary["centre_bearing_count"] == 2
    assert summary["mean_oc_milli_minutes"] == 0
    assert summary["rms_oc_milli_minutes"] == 3600
    assert summary["max_abs_oc_milli_minutes"] == 3600
    assert payload["total"] == 3
    suggestion = payload["refinement"]
    assert isinstance(suggestion, dict) and suggestion["exact_fit"] is True
    empty = observations.oc_report(store, "hd1-b", limit=1)
    assert len(empty["records"]) == 1  # type: ignore[arg-type]


def test_oc_report_without_centres(store: Store) -> None:
    seed_candidate(store)
    payload = observations.oc_report(store, "hd1-b")
    summary = payload["summary"]
    assert isinstance(summary, dict)
    assert summary["centre_bearing_count"] == 0
    assert summary["mean_oc_milli_minutes"] is None
    assert payload["refinement"] is None
    assert payload["refinement_unavailable"] == "insufficient_observations"


def test_refinement_known_line_and_apply(store: Store) -> None:
    seed_candidate(store)
    for cycle in (0, 10, 20):
        record(store, cycle, EPOCH_MICRO + 2000 + cycle * 2_500_001)
    suggestion = refinement.refinement_suggestion(store, "hd1-b")
    proposed = suggestion["suggested"]
    assert isinstance(proposed, dict)
    assert proposed["period_micro_days"] == 2_500_001
    assert proposed["epoch_micro_days"] == EPOCH_MICRO + 2000
    assert proposed["rms_milli_minutes"] == 0
    assert proposed["observation_count"] == 3 and proposed["cycle_span"] == 20
    applied = refinement.apply_refinement(store, actor=ACTOR, code="hd1-b", notes="2027 fit")
    assert applied["ephemeris_version"] == 2
    assert applied["period_days"] == "2.500001"
    versions, total = refinement.list_ephemeris_versions(store, "hd1-b")
    assert total == 2
    assert versions[0]["source"] == "initial"
    assert versions[0]["period_micro_days"] == 2_500_000  # old preserved
    assert versions[1]["source"] == "refinement" and versions[1]["notes"] == "2027 fit"
    assert versions[1]["period_days"] == "2.500001"
    # O-C under the new ephemeris is now zero; stored offsets remain.
    payload = observations.oc_report(store, "hd1-b")
    assert payload["summary"]["rms_oc_milli_minutes"] == 0  # type: ignore[index]
    assert payload["records"][0]["centre_offset_milli_minutes"] == 2880  # type: ignore[index]
    with raises_code(StateError, "ephemeris_unchanged"):
        refinement.apply_refinement(store, actor=ACTOR, code="hd1-b")


def test_refinement_noisy_fit_matches_independent_fraction(store: Store) -> None:
    seed_candidate(store)
    points = [(0, 3000), (4, 10_000_100), (9, 22_499_800), (15, 37_500_400)]
    for cycle, offset in points:
        record(store, cycle, EPOCH_MICRO + offset)
    # Independent exact least squares over the same points.
    count = len(points)
    sum_x = sum(cycle for cycle, _ in points)
    sum_y = sum(EPOCH_MICRO + offset for _, offset in points)
    sum_xx = sum(cycle * cycle for cycle, _ in points)
    sum_xy = sum(cycle * (EPOCH_MICRO + offset) for cycle, offset in points)
    slope = Fraction(count * sum_xy - sum_x * sum_y, count * sum_xx - sum_x * sum_x)
    intercept = (Fraction(sum_y) - slope * sum_x) / count
    proposed = refinement.refinement_suggestion(store, "hd1-b")["suggested"]
    assert isinstance(proposed, dict)
    assert proposed["period_micro_days"] == round(slope)
    assert proposed["epoch_micro_days"] == round(intercept)
    assert proposed["period_uncertainty_micro_days"] > 0
    assert proposed["epoch_uncertainty_micro_days"] > 0
    assert proposed["exact_fit"] is False


def test_refinement_refusals(store: Store) -> None:
    seed_candidate(store)
    with raises_code(StateError, "insufficient_observations"):
        refinement.refinement_suggestion(store, "hd1-b")
    record(store, 0, EPOCH_MICRO)
    record(store, 0, EPOCH_MICRO + 1000, status="partial")
    with raises_code(StateError, "insufficient_observations"):
        refinement.apply_refinement(store, actor=ACTOR, code="hd1-b")
    with raises_code(NotFoundError, "candidate_not_found"):
        refinement.list_ephemeris_versions(store, "ghost-b")
    # A wild slope leaves the declared period bounds.
    wild = [(0, EPOCH_MICRO), (1, EPOCH_MICRO + 40_000_000_000)]
    with raises_code(StateError, "refinement_out_of_bounds"):
        refinement.fit_ephemeris(wild)
    shifted = [(0, 2_399_999_000_000), (10, 2_399_999_000_000 + 25_000_000)]
    with raises_code(StateError, "refinement_out_of_bounds"):
        refinement.fit_ephemeris(shifted)


def test_migration_22_upgrade_preserves_data(tmp_path: Path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    path = tmp_path / "upgrade.db"
    with store_at_schema(path, monkeypatch, 21) as old:
        assert old.schema_version() == 21
        assert "planet_candidates" not in table_names(old)
        seed_network(old)
    with store_at_latest(path, monkeypatch) as upgraded:
        assert upgraded.schema_version() == LATEST_VERSION == 22
        names = table_names(upgraded)
        assert {
            "planet_candidates",
            "ephemeris_versions",
            "transit_observations",
            "rv_observations",
        } <= names
        candidate = make_candidate(upgraded)
        assert candidate["code"] == "hd1-b"
        assert upgraded.query_one("SELECT COUNT(*) AS n FROM targets")["n"] == 1
