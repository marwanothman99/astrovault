"""Light-curve statistics, period recovery, classification, eclipses.

Hand-computed chi-square: magnitudes 10000/10100/9900 milli with
sigma 100 each have weighted mean 10000 and chi2 exactly 2 over
2 degrees of freedom. The synthetic periodic series carries a
300 milli-magnitude sinusoid at 2.5 days; the eclipsing series
is flat at 12000 with a 1000 milli dip for 5% of a 3-day cycle.
Eclipse timings drift one minute per 2.5-day cycle, so O-C
residuals are 0/60/120 seconds and refinement recovers the
drifted period exactly.
"""

from __future__ import annotations

import math
import random
from datetime import UTC, datetime, timedelta
from fractions import Fraction

from astrovault import eclipse_events, lightcurve, lightcurve_period
from astrovault.errors import ConflictError, StateError
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code
from tests.photometry_seed import make_point

START = datetime(2027, 3, 1, tzinfo=UTC)


def _stamp(moment: datetime) -> str:
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _series(store: Store, samples: list[tuple[datetime, int]], sigma: int = 20) -> None:
    for moment, magnitude in samples:
        make_point(
            store,
            observed_at=_stamp(moment),
            magnitude=None,
            magnitude_milli=magnitude,
            uncertainty=None,
            uncertainty_milli=sigma,
        )


def test_chi2_hand_computed(photometry_store: Store) -> None:
    values = [10_000, 10_100, 9_900]
    assert lightcurve.weighted_mean_fraction(values, [100, 100, 100]) == Fraction(10_000)
    assert lightcurve.chi2_fraction(values, [100, 100, 100]) == Fraction(2)
    _series(
        photometry_store,
        [(START + timedelta(hours=index), value) for index, value in enumerate(values)],
        sigma=100,
    )
    stats = lightcurve.variability_stats(photometry_store, target_code="var-1", filter_name="V")
    assert stats["chi2_exact"] == "2/1" and stats["reduced_chi2_milli"] == 1_000
    assert stats["amplitude_p95_p5_milli"] == 200
    assert stats["weighted_mean_milli"] == 10_000 and stats["median_milli"] == 10_000


def test_stetson_like_sign(photometry_store: Store) -> None:
    correlated = [10_000, 10_200, 10_400, 10_200, 10_000, 9_800, 9_600, 9_800]
    assert lightcurve.stetson_paired_index(correlated, [50] * 8) > 0
    alternating = [10_200, 9_800] * 4
    assert lightcurve.stetson_paired_index(alternating, [50] * 8) < 0


def _sinusoid(store: Store) -> None:
    samples = []
    for index in range(60):
        days = index * 0.5
        magnitude = 12_000 + round(300 * math.sin(2 * math.pi * days / 2.5))
        samples.append((START + timedelta(hours=index * 12), magnitude))
    _series(store, samples)


def test_period_recovery_synthetic(photometry_store: Store) -> None:
    _sinusoid(photometry_store)
    report = lightcurve_period.period_search(
        photometry_store,
        target_code="var-1",
        filter_name="V",
        min_period_days="0.5",
        max_period_days="10",
    )
    records = report["records"]
    assert isinstance(records, list) and records
    top = records[0]
    assert abs(int(top["period_micro_days"]) - 2_500_000) < 50_000
    assert int(top["power_milli"]) > 900
    assert abs(int(top["semi_amplitude_milli"]) - 300) < 30


def test_phase_fold_bins(photometry_store: Store) -> None:
    _sinusoid(photometry_store)
    folded = lightcurve_period.phase_fold(
        photometry_store, target_code="var-1", filter_name="V", period_days="2.5", bins=10
    )
    records = folded["records"]
    assert isinstance(records, list) and len(records) == 10
    assert sum(int(record["count"]) for record in records) == 60
    means = [int(record["mean_milli"]) for record in records if record["mean_milli"] is not None]
    assert max(means) - min(means) > 400


def test_classify_stable_periodic_insufficient(photometry_store: Store) -> None:
    _series(
        photometry_store,
        [
            (START + timedelta(hours=index * 6), 12_000 + (index % 3 - 1) * 10)
            for index in range(20)
        ],
        sigma=50,
    )
    stable = lightcurve.classify(photometry_store, target_code="var-1", filter_name="V")
    assert stable["classification"] == "stable"
    sparse = lightcurve.classify(photometry_store, target_code="comp-1", filter_name="V")
    assert sparse["classification"] == "insufficient-data"
    assert sparse["reasons"] == ["too_few_points"]


def test_classify_periodic(photometry_store: Store) -> None:
    _sinusoid(photometry_store)
    report = lightcurve.classify(
        photometry_store,
        target_code="var-1",
        filter_name="V",
        min_period_days="0.5",
        max_period_days="10",
    )
    assert report["classification"] == "periodic", report["reasons"]


def test_classify_eclipsing(photometry_store: Store) -> None:
    samples = []
    for index in range(240):
        hours = index * 3
        phase = (hours % 72) / 72
        magnitude = 13_000 if phase < 0.05 else 12_000
        samples.append((START + timedelta(hours=hours), magnitude))
    _series(photometry_store, samples)
    report = lightcurve.classify(
        photometry_store,
        target_code="var-1",
        filter_name="V",
        min_period_days="0.5",
        max_period_days="10",
    )
    assert report["classification"] == "eclipsing", report["reasons"]
    assert int(report["eclipse_depth_milli"]) >= 500  # type: ignore[arg-type]


def test_classify_irregular(photometry_store: Store) -> None:
    generator = random.Random(42)
    samples = [
        (START + timedelta(hours=index * 7), 12_000 + generator.randint(-450, 450))
        for index in range(40)
    ]
    _series(photometry_store, samples)
    report = lightcurve.classify(
        photometry_store,
        target_code="var-1",
        filter_name="V",
        min_period_days="0.5",
        max_period_days="10",
    )
    assert report["classification"] == "irregular", report["reasons"]


def test_period_search_insufficient(photometry_store: Store) -> None:
    make_point(photometry_store)
    with raises_code(StateError, "insufficient_observations"):
        lightcurve_period.period_search(
            photometry_store,
            target_code="var-1",
            filter_name="V",
            min_period_days="0.5",
            max_period_days="10",
        )
    with raises_code(StateError, "insufficient_observations"):
        lightcurve.variability_stats(photometry_store, target_code="var-1", filter_name="V")


def _eclipses(store: Store) -> None:
    for stamp in ("2027-03-01T00:00:00Z", "2027-03-03T12:01:00Z", "2027-03-06T00:02:00Z"):
        eclipse_events.record_eclipse(
            store,
            actor=ACTOR,
            target_code="var-1",
            observed_at=stamp,
            uncertainty_seconds=60,
            depth="1.000",
            instrument_code="cam-1",
        )


def test_eclipse_record_and_list(photometry_store: Store) -> None:
    _eclipses(photometry_store)
    rows, total = eclipse_events.list_eclipses(photometry_store, target_code="var-1")
    assert total == 3 and rows[0]["depth_milli"] == 1_000 and rows[0]["depth"] == "1"
    with raises_code(ConflictError, "eclipse_event_exists"):
        eclipse_events.record_eclipse(
            photometry_store,
            actor=ACTOR,
            target_code="var-1",
            observed_at="2027-03-01T00:00:00Z",
        )
    # A secondary minimum at the same instant is a different event.
    eclipse_events.record_eclipse(
        photometry_store,
        actor=ACTOR,
        target_code="var-1",
        observed_at="2027-03-01T00:00:00Z",
        kind="secondary",
    )


def test_eclipse_oc_and_refine(photometry_store: Store) -> None:
    _eclipses(photometry_store)
    oc = eclipse_events.eclipse_oc(
        photometry_store,
        target_code="var-1",
        period_days="2.5",
        epoch_at="2027-03-01T00:00:00Z",
    )
    records = oc["records"]
    assert isinstance(records, list)
    assert [record["cycle"] for record in records] == [0, 1, 2]
    assert [record["oc_seconds"] for record in records] == [0, 60, 120]
    refined = eclipse_events.eclipse_refine(
        photometry_store,
        target_code="var-1",
        period_days="2.5",
        epoch_at="2027-03-01T00:00:00Z",
    )
    assert refined["suggested_period_micro_days"] == 2_500_694
    assert refined["suggested_epoch_at"] == "2027-03-01T00:00:00Z"
    assert refined["rms_seconds"] == 0 and refined["exact_fit"] is False


def test_eclipse_refine_insufficient(photometry_store: Store) -> None:
    with raises_code(StateError, "insufficient_observations"):
        eclipse_events.eclipse_oc(
            photometry_store,
            target_code="var-1",
            period_days="2.5",
            epoch_at="2027-03-01T00:00:00Z",
        )
    with raises_code(StateError, "insufficient_observations"):
        eclipse_events.eclipse_refine(
            photometry_store,
            target_code="var-1",
            period_days="2.5",
            epoch_at="2027-03-01T00:00:00Z",
        )
