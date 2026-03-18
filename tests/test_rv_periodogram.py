"""Radial velocities, Lomb-Scargle recovery, phase folding, priority, CLI.

Recovery: 80 velocities over ~119 days carry a 12 m/s sinusoid at
7.3 days plus deterministic pseudo-noise; the periodogram's top peak
must land within 0.05 days of the injected period with power
above 0.9. Phase bins are hand-computed in the test. Depth SNR:
magnitude 10 at 5000 bps throughput is 5000 e/s, so 180 minutes
collects 54,000,000 e- and photometric SNR is about 7348; a
10000 ppm depth gives depth SNR about 73.5.

The injected sinusoid uses deterministic pseudo-noise
(``sin(index * 78.233)``) rather than a seeded generator, so
the recovery assertions are stable across Python versions and
the noise has no hidden correlation with the sampling. Peak
separation is tested on a narrow 7-8 day range where the
resolution element admits at most a few distinct peaks, which
exercises the shoulder-skipping path a wide range rarely
touches. Degenerate frequencies and false-alarm underflow are
unit-tested directly because reaching them through the public
periodogram would need contrived series that obscure intent.
Priority tests assert the score decomposition arithmetically
(4000 + 4000 + 2000) and each reason code in isolation, so a
weight change fails loudly here rather than silently
reordering a follow-up queue. The CLI end-to-end walks the
operator's actual path — create, predict, observe, record,
O-C, priority, velocities, phase, health, metrics — in one
database, because the seams between groups are where a round
like this usually breaks.
"""

import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from astrovault import instruments, rv_periodogram, throughput
from astrovault import periodogram as periodogram_core
from astrovault import rv_observations as rv
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, json_cmd, make_exposure, raises_code, run_cmd
from tests.exoplanet_seed import (
    bulk_velocities,
    make_candidate,
    make_star,
    periodogram_report,
    priority_report,
    seed_candidate,
)


def record_rv(store: Store, at: str, velocity: int, **overrides: object) -> dict:
    values: dict[str, object] = {
        "target_code": "hd1",
        "observed_at": at,
        "velocity_milli_m_s": velocity,
        "uncertainty_milli_m_s": 1500,
        "instrument_code": "spec-1",
    }
    values.update(overrides)
    return rv.record_rv_observation(store, actor=ACTOR, **values)  # type: ignore[arg-type]


def test_record_rv_exact_units_and_listing(candidate_store: Store) -> None:
    row = record_rv(
        candidate_store,
        "2027-03-01T04:00:00Z",
        0,
        velocity_milli_m_s=None,
        velocity_m_s="-12.345",
        uncertainty_milli_m_s=None,
        uncertainty_m_s="0.8",
        candidate_code="hd1-b",
    )
    assert row["velocity_milli_m_s"] == -12_345 and row["velocity_m_s"] == "-12.345"
    assert row["uncertainty_milli_m_s"] == 800 and row["uncertainty_m_s"] == "0.8"
    record_rv(candidate_store, "2027-03-02T04:00:00Z", 5000)
    fetched = rv.get_rv_observation(candidate_store, int(row["id"]))
    assert fetched["candidate_code"] == "hd1-b"
    rows, total = rv.list_rv_observations(candidate_store, target_code="hd1")
    assert total == 2 and rows[0]["observed_at"] < rows[1]["observed_at"]
    rows, total = rv.list_rv_observations(candidate_store, candidate_code="hd1-b")
    assert total == 1
    rows, total = rv.list_rv_observations(candidate_store, instrument_code="spec-1")
    assert total == 2


def test_record_rv_refusals(candidate_store: Store) -> None:
    record_rv(candidate_store, "2027-03-01T04:00:00Z", 1000)
    with raises_code(ConflictError, "rv_observation_exists"):
        record_rv(candidate_store, "2027-03-01T04:00:00Z", 2000)
    with raises_code(StateError, "instrument_not_spectrograph"):
        record_rv(candidate_store, "2027-03-02T04:00:00Z", 1000, instrument_code="cam-1")
    with raises_code(NotFoundError, "target_not_found"):
        record_rv(candidate_store, "2027-03-02T04:00:00Z", 1000, target_code="ghost-1")
    with raises_code(NotFoundError, "candidate_not_found"):
        record_rv(candidate_store, "2027-03-02T04:00:00Z", 1000, candidate_code="ghost-b")
    make_star(candidate_store, "other-1", ra_deg=10.0, dec_deg=10.0)
    with raises_code(StateError, "candidate_target_mismatch"):
        record_rv(
            candidate_store,
            "2027-03-02T04:00:00Z",
            1000,
            target_code="other-1",
            candidate_code="hd1-b",
        )
    with raises_code(ValidationError, "out_of_range"):
        record_rv(candidate_store, "2027-03-02T04:00:00Z", 1000, uncertainty_milli_m_s=0)
    with raises_code(ValidationError, "ambiguous_quantity"):
        record_rv(candidate_store, "2027-03-02T04:00:00Z", 1000, velocity_m_s="1")
    with raises_code(NotFoundError, "rv_observation_not_found"):
        rv.get_rv_observation(candidate_store, 999)
    with raises_code(NotFoundError, "target_not_found"):
        rv.list_rv_observations(candidate_store, target_code="ghost-1")
    with raises_code(NotFoundError, "instrument_not_found"):
        rv.list_rv_observations(candidate_store, instrument_code="ghost-1")
    instruments.set_instrument_status(
        candidate_store, actor=ACTOR, code="spec-1", status="maintenance"
    )
    instruments.set_instrument_status(candidate_store, actor=ACTOR, code="spec-1", status="retired")
    with raises_code(StateError, "instrument_retired"):
        record_rv(candidate_store, "2027-03-03T04:00:00Z", 1000)


def test_record_rv_exposure_link(run_with_target: Store) -> None:
    store = run_with_target
    instruments.create_instrument(
        store, actor=ACTOR, code="spec-1", name="Spectrograph", kind="spectrograph"
    )
    exposure = make_exposure(store)

    def linked(exposure_id: int, at: str = "2027-03-01T20:05:00Z") -> dict:
        return rv.record_rv_observation(
            store,
            actor=ACTOR,
            target_code="m31",
            observed_at=at,
            velocity_milli_m_s=1000,
            uncertainty_milli_m_s=500,
            instrument_code="spec-1",
            exposure_id=exposure_id,
        )

    with raises_code(StateError, "exposure_mismatch"):
        linked(int(exposure["id"]))
    store.conn.execute(
        "UPDATE exposures SET instrument_code = 'spec-1' WHERE id = ?", (exposure["id"],)
    )
    assert linked(int(exposure["id"]))["exposure_id"] == exposure["id"]
    with raises_code(NotFoundError, "exposure_not_found"):
        linked(999, at="2027-03-01T21:05:00Z")


def seed_sinusoid(store: Store, *, period_days: float = 7.3, count: int = 80) -> None:
    """Bulk-insert the synthetic series; recording itself is tested above."""
    origin = datetime(2027, 1, 1, 4, tzinfo=timezone.utc)
    samples = []
    for index in range(count):
        offset_days = index * 1.5 + ((index * 37) % 10) / 10.0
        moment = origin + timedelta(minutes=round(offset_days * 1440))
        velocity = (
            12_000 * math.sin(2 * math.pi * offset_days / period_days + 0.7)
            + 3000
            + 1200 * math.sin(index * 78.233)
        )
        samples.append((moment.strftime("%Y-%m-%dT%H:%M:%SZ"), round(velocity)))
    bulk_velocities(store, samples, candidate_code="hd1-b")


def test_periodogram_recovers_injected_period(candidate_store: Store) -> None:
    seed_sinusoid(candidate_store)
    payload = periodogram_report(candidate_store, candidate_code="hd1-b")
    assert payload["observation_count"] == 80
    peaks = payload["records"]
    assert isinstance(peaks, list) and len(peaks) == 5
    top = peaks[0]
    assert abs(int(top["period_micro_days"]) / 1_000_000 - 7.3) < 0.05
    assert int(top["power_milli"]) > 900
    # Injected semi-amplitude 12 m/s; maximum near phase 0.139
    # (sinusoid phase 0.7 rad), fitted peak frequency shifts it.
    assert abs(int(top["semi_amplitude_milli_m_s"]) - 12_000) < 1500
    assert 100 < int(top["phase_of_maximum_milli"]) < 260
    assert top["false_alarm_ppm"] == 0
    assert int(top["log10_false_alarm_milli"]) < -6000
    assert [peak["rank"] for peak in peaks] == [1, 2, 3, 4, 5]
    powers = [int(peak["power_milli"]) for peak in peaks]
    assert powers == sorted(powers, reverse=True)


def test_periodogram_refusals(candidate_store: Store) -> None:
    with raises_code(StateError, "insufficient_observations"):
        periodogram_report(candidate_store)
    seed_sinusoid(candidate_store, count=20)
    with raises_code(ValidationError, "invalid_period_range"):
        periodogram_report(candidate_store, min_period_days="30", max_period_days="1")
    with raises_code(ValidationError, "periodogram_grid_too_large"):
        periodogram_report(
            candidate_store, min_period_days="0.01", max_period_days="365", oversample=20
        )
    with raises_code(ValidationError, "out_of_range"):
        periodogram_report(candidate_store, top=21)
    with raises_code(StateError, "candidate_target_mismatch"):
        make_star(candidate_store, "other-1", ra_deg=10.0, dec_deg=10.0)
        periodogram_report(candidate_store, target_code="other-1", candidate_code="hd1-b")


def test_periodogram_constant_series(candidate_store: Store) -> None:
    for index in range(10):
        record_rv(candidate_store, f"2027-03-{index + 1:02d}T04:00:00Z", 5000)
    with raises_code(StateError, "constant_series"):
        periodogram_report(candidate_store)


def test_phase_fold_exact_bins(candidate_store: Store) -> None:
    # Period 2.5 d from 2027-03-01T00:00Z; phases 0, .25, .5, .75, 0.
    record_rv(candidate_store, "2027-03-01T00:00:00Z", 1000, uncertainty_milli_m_s=1000)
    record_rv(candidate_store, "2027-03-01T15:00:00Z", 3000)
    record_rv(candidate_store, "2027-03-02T06:00:00Z", -1000)
    record_rv(candidate_store, "2027-03-02T21:00:00Z", 500)
    record_rv(candidate_store, "2027-03-03T12:00:00Z", 2000, uncertainty_milli_m_s=2000)
    payload = rv_periodogram.phase_fold(
        candidate_store,
        target_code="hd1",
        period_days="2.5",
        epoch_at="2027-03-01T00:00:00Z",
        bins=4,
    )
    records = payload["records"]
    assert isinstance(records, list)
    assert [row["count"] for row in records] == [2, 1, 1, 1]
    assert [row["mean_milli_m_s"] for row in records] == [1500, 3000, -1000, 500]
    # Weighted bin 0: (1000/1e6 + 2000/4e6) / (1/1e6 + 1/4e6) = 1200.
    assert records[0]["weighted_mean_milli_m_s"] == 1200
    assert records[0]["min_milli_m_s"] == 1000 and records[0]["max_milli_m_s"] == 2000
    assert records[1]["phase_start_milli"] == 250 and records[1]["phase_end_milli"] == 500
    sparse = rv_periodogram.phase_fold(
        candidate_store, target_code="hd1", period_days="2.5", bins=10
    )
    empty = [row for row in sparse["records"] if row["count"] == 0]  # type: ignore[union-attr]
    assert empty and empty[0]["mean_milli_m_s"] is None
    with raises_code(ValidationError, "out_of_range"):
        rv_periodogram.phase_fold(candidate_store, target_code="hd1", period_days="2.5", bins=1)


def test_phase_fold_without_velocities(candidate_store: Store) -> None:
    with raises_code(StateError, "insufficient_observations"):
        rv_periodogram.phase_fold(candidate_store, target_code="hd1", period_days="2.5")


def test_followup_priority_ranking_and_scores(candidate_store: Store) -> None:
    make_candidate(
        candidate_store,
        "hd1-c",
        name="HD 1 c",
        period_days="5",
        depth_ppm=20_000,
        status="confirmed",
    )
    throughput.record_throughput(
        candidate_store,
        actor=ACTOR,
        instrument_code="cam-1",
        filter_name="V",
        measured_on="2027-02-15",
        throughput_bps=5000,
        zeropoint="19.25",
    )
    payload = priority_report(candidate_store)
    assert payload["ok"] is True and payload["throughput_bps"] == 5000
    assert payload["throughput_measured_on"] == "2027-02-15"
    records = payload["records"]
    assert isinstance(records, list)
    first, second = records
    assert first["candidate_code"] == "hd1-b" and first["rank"] == 1
    assert first["coverage_bps"] == 10_000 and first["next_cycle"] == 0
    assert abs(int(first["depth_snr_milli"]) - 73_479) < 100
    assert first["score_bps"] == 10_000  # 4000 coverage + 4000 SNR + 2000 status
    assert second["candidate_code"] == "hd1-c" and second["score_bps"] == 9200
    assert second["status_score_bps"] == 1200


def test_followup_priority_reasons(candidate_store: Store) -> None:
    make_star(candidate_store, "north-1", dec_deg=85.0, magnitude=None)
    make_candidate(candidate_store, "north-b", target_code="north-1", name="North b")
    payload = priority_report(candidate_store, horizon_days=10)
    assert payload["ok"] is False
    records = {row["candidate_code"]: row for row in payload["records"]}  # type: ignore[union-attr]
    # No throughput measured and none passed: SNR unknown, stated.
    assert records["hd1-b"]["depth_snr_milli"] is None
    assert records["hd1-b"]["reasons"] == ["throughput_not_measured"]
    assert records["north-b"]["next_centre_at"] is None
    assert records["north-b"]["reasons"] == ["no_observable_transit_in_horizon"]
    assert records["north-b"]["rank"] == 2  # observable candidates rank first
    explicit = priority_report(candidate_store, horizon_days=10, throughput_bps=5000)
    explicit_records = {row["candidate_code"]: row for row in explicit["records"]}  # type: ignore[union-attr]
    assert explicit_records["hd1-b"]["depth_snr_milli"] is not None
    with raises_code(ValidationError, "out_of_range"):
        priority_report(candidate_store, horizon_days=91)
    with raises_code(NotFoundError, "instrument_not_found"):
        priority_report(candidate_store, instrument_code="ghost-1")


def test_followup_priority_unknown_magnitude(candidate_store: Store) -> None:
    make_star(candidate_store, "faint-1", magnitude=None)
    make_candidate(candidate_store, "faint-b", target_code="faint-1", name="Faint b")
    payload = priority_report(candidate_store, throughput_bps=5000)
    records = {row["candidate_code"]: row for row in payload["records"]}  # type: ignore[union-attr]
    assert records["faint-b"]["reasons"] == ["target_magnitude_unknown"]
    assert records["faint-b"]["coverage_bps"] == 10_000


@pytest.mark.parametrize("group", ["candidate", "transit", "rv"])
def test_cli_groups_registered(blank_db: Path, capsys, group: str) -> None:  # type: ignore[no-untyped-def]
    assert run_cmd(blank_db, f"{group} list") == 0
    capsys.readouterr()


def test_cli_exoplanet_end_to_end(blank_db: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = blank_db
    for command in (
        'site create cerro-alto --name "Cerro Alto" --latitude -30.2 '
        "--longitude -70.7 --elevation-m 2200",
        "institution create astro-inst --name Institute",
        "investigator create pi-1 --institution astro-inst --name Pat "
        "--email pat@example.org --role observer",
        "target create hd1 --name HD1 --object-type star --ra-deg 148 "
        "--dec-deg -30 --magnitude 10",
        "instrument create cam-1 --name Camera --kind imager",
        "instrument create spec-1 --name Spectrograph --kind spectrograph",
    ):
        assert run_cmd(db, command) == 0, command
    code, created = json_cmd(
        db,
        capsys,
        "candidate create hd1-b --target hd1 --name HD1b --period-days 2.5 "
        "--epoch-days 2461465.666667 --duration-minutes 180 --depth-ppm 10000",
    )
    assert code == 0 and created["period_days"] == "2.5"
    code, shown = json_cmd(db, capsys, "candidate show hd1-b")
    assert code == 0 and shown["ephemeris_version"] == 1
    code, predicted = json_cmd(
        db, capsys, "transit predict hd1-b --from 2027-03-01 --to 2027-03-06"
    )
    assert code == 0 and predicted["total"] == 3
    code, observable = json_cmd(
        db,
        capsys,
        "transit observable hd1-b --site cerro-alto --from 2027-03-01 --to 2027-03-06",
    )
    assert code == 0 and observable["total"] == 2
    code, recorded = json_cmd(
        db,
        capsys,
        "transit record --candidate hd1-b --cycle 0 "
        "--observed-centre-days 2461465.669167 --observer pi-1 --depth-ppm 9800",
    )
    assert code == 0 and recorded["centre_offset_milli_minutes"] == 3600
    code, oc = json_cmd(db, capsys, "transit oc hd1-b")
    assert code == 0 and oc["summary"]["centre_bearing_count"] == 1
    assert oc["refinement_unavailable"] == "insufficient_observations"
    code, priority_payload = json_cmd(
        db,
        capsys,
        "candidate priority --site cerro-alto --instrument cam-1 "
        "--from 2027-03-01 --throughput-bps 5000",
    )
    assert code == 0 and priority_payload["records"][0]["candidate_code"] == "hd1-b"
    code, velocity = json_cmd(
        db,
        capsys,
        "rv record --target hd1 --at 2027-03-01T04:00:00Z --velocity-m-s -12.5 "
        "--uncertainty-m-s 0.8 --instrument spec-1 --candidate hd1-b",
    )
    assert code == 0 and velocity["velocity_milli_m_s"] == -12_500
    code, phase = json_cmd(db, capsys, "rv phase --target hd1 --period-days 2.5 --bins 4")
    assert code == 0 and phase["observation_count"] == 1
    code, health = json_cmd(db, capsys, "health")
    assert code == 0 and health["counts"]["planet_candidates"] == 1
    assert health["exoplanets"]["candidate_planets"] == 1
    assert health["exoplanets"]["rv_observations"] == 1
    code, metrics_payload = json_cmd(db, capsys, "metrics")
    assert code == 0
    assert metrics_payload["by_status"]["planet_candidate"] == {"candidate": 1}
    assert metrics_payload["exoplanets"]["transit_observations"] == 1
    code, _payload = json_cmd(db, capsys, "candidate status hd1-b confirmed")
    assert code == 0
    code, listed = json_cmd(db, capsys, "candidate list --status confirmed")
    assert code == 0 and listed["total"] == 1


def test_periodogram_degenerate_power_and_false_alarm_edges() -> None:
    # Samples exactly one trial period apart: cos/sin sums degenerate.
    times = [float(index * 10) for index in range(8)]
    values = [float(index * 1000) for index in range(8)]
    weights = [1.0 / 8] * 8
    mean = sum(values) / 8
    variance = sum(value * value for value in values) / 8 - mean * mean
    assert periodogram_core._fit_at(0.1, times, values, weights, mean, variance) == (0.0, 0.0, 0.0)
    # Zero power is certainly a false alarm; near-unit power at large
    # n underflows the ppm figure but keeps an honest log10 ordering.
    assert periodogram_core._false_alarm(0.0, 80, 100.0) == (1_000_000, 0)
    ppm, log10_milli = periodogram_core._false_alarm(0.999999, 5000, 10.0)
    assert ppm == 0 and log10_milli < -300_000


def test_periodogram_too_many_and_no_baseline(candidate_store: Store) -> None:
    samples = [
        (
            f"2027-{(index // 1440) % 12 + 1:02d}-{(index // 60) % 28 + 1:02d}"
            f"T{index % 24:02d}:{index % 60:02d}:00Z",
            index,
        )
        for index in range(5001)
    ]
    bulk_velocities(candidate_store, samples)
    with raises_code(StateError, "too_many_observations"):
        periodogram_report(candidate_store)


def test_periodogram_single_instant_baseline(candidate_store: Store) -> None:
    for index in range(8):
        code = f"spec-{index + 2}"
        instruments.create_instrument(
            candidate_store,
            actor=ACTOR,
            code=code,
            name=f"Spectrograph {index}",
            kind="spectrograph",
        )
        record_rv(candidate_store, "2027-03-01T04:00:00Z", index * 1000, instrument_code=code)
    with raises_code(StateError, "insufficient_baseline"):
        periodogram_report(candidate_store)


def test_periodogram_narrow_range_peak_separation(candidate_store: Store) -> None:
    seed_sinusoid(candidate_store)
    payload = periodogram_report(candidate_store, min_period_days="7", max_period_days="8", top=5)
    peaks = payload["records"]
    assert isinstance(peaks, list) and 1 <= len(peaks) < 5
    assert abs(int(peaks[0]["period_micro_days"]) / 1_000_000 - 7.3) < 0.05
    single = periodogram_report(candidate_store, top=1)
    assert len(single["records"]) == 1  # type: ignore[arg-type]


def test_priority_scan_cap_reason(candidate_store: Store) -> None:
    make_star(candidate_store, "north-1", dec_deg=85.0, magnitude=None)
    make_candidate(
        candidate_store,
        "north-b",
        target_code="north-1",
        name="North b",
        period_days="0.01",
        duration_minutes=60,
    )
    payload = priority_report(candidate_store, horizon_days=30, throughput_bps=5000)
    records = {row["candidate_code"]: row for row in payload["records"]}  # type: ignore[union-attr]
    assert records["north-b"]["reasons"] == ["scan_cap_reached"]
    assert records["north-b"]["next_centre_at"] is None


def test_exoplanet_metrics_empty_and_prometheus(store: Store) -> None:
    from astrovault.metrics import exoplanet_counts, metrics
    from astrovault.metrics_prometheus import render_prometheus

    counts = exoplanet_counts(store)
    assert counts["planet_candidates"] == 0
    assert counts["upcoming_observable_transits_7d"] == 0
    seed_candidate(store)
    payload = metrics(store)
    exoplanets = payload["exoplanets"]
    assert isinstance(exoplanets, dict)
    assert exoplanets["candidate_planets"] == 1
    assert exoplanets["ephemeris_versions"] == 1
    assert isinstance(exoplanets["upcoming_observable_transits_7d"], int)
    exposition = render_prometheus(store)
    assert "astrovault_exoplanets_candidate_planets 1" in exposition
    assert 'entity="planet_candidate",status="candidate"' in exposition


def test_periodogram_top_twenty_separates_peaks(candidate_store: Store) -> None:
    seed_sinusoid(candidate_store)
    payload = periodogram_report(candidate_store, top=20)
    peaks = payload["records"]
    assert isinstance(peaks, list) and len(peaks) == 20
    frequencies = [1_000_000 / int(peak["period_micro_days"]) for peak in peaks]
    baseline = int(payload["baseline_milli_days"]) / 1000  # type: ignore[arg-type]
    for left in frequencies:
        for right in frequencies:
            if left is not right:
                assert abs(left - right) >= 1.0 / baseline - 1e-9


def test_periodogram_close_peaks_within_resolution_skipped(
    candidate_store: Store,
) -> None:
    # Two sinusoids 0.3 days apart in period: their frequency
    # separation (about 0.0054/day) is inside one resolution
    # element (1/119 days), so only the stronger may be chosen.
    origin = datetime(2027, 1, 1, 4, tzinfo=timezone.utc)
    samples = []
    for index in range(80):
        offset = index * 1.5 + ((index * 37) % 10) / 10.0
        moment = origin + timedelta(minutes=round(offset * 1440))
        velocity = 12_000 * math.sin(2 * math.pi * offset / 7.3 + 0.7) + 9_000 * math.sin(
            2 * math.pi * offset / 7.6 + 1.9
        )
        samples.append((moment.strftime("%Y-%m-%dT%H:%M:%SZ"), round(velocity)))
    bulk_velocities(candidate_store, samples)
    payload = periodogram_report(candidate_store, top=20)
    periods = [int(peak["period_micro_days"]) / 1_000_000 for peak in payload["records"]]  # type: ignore[union-attr]
    near = [period for period in periods if 7.0 < period < 7.9]
    assert len(near) == 1
