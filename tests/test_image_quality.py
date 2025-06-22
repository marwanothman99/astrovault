"""Image quality: readings, nightly order statistics, correlation.

Hand-computed expectations: nearest-rank percentiles of
[600..1500 step 100] (n=10) are p10=600, median=1000, p90=1400, and
the median of an even count is the lower middle value. The seeded
night 2027-03-01 (noon-to-noon, so the after-midnight readings belong
to it) has seeing [800, 1000, 1200, 600]: median 800, p10 600, p90
1200, mean 900, fractions below 800/1000/1500 of 2500/5000/10000 bps,
and wind [3, 5, 7, 1] m/s against seeing exactly linear, so the
correlation is 1000 milli. A second dataset, wind tenths
[10, 20, 30, 40] against seeing [500, 700, 800, 1100], has exact sums
giving r = 38000/sqrt(2000*750000) = 0.981..., 981 milli, r^2 9627 bps.

Custom thresholds are strict: two samples exactly at 1400
milli-arcsec do not count below a 1400 threshold. Wind rising
while seeing falls exactly linearly gives correlation -1000
milli, and scoping the summary to one telescope excludes a
site-level manual reading from both the statistics and the
correlation pairs.
"""

from astrovault import image_quality, iq_reports
from astrovault.errors import ConflictError, ValidationError
from astrovault.iq_reports import night_of, percentile_nearest_rank
from astrovault.store import Store
from tests.conftest import factory, make_reading, raises_code

make_iq = factory(
    image_quality.record_iq_reading,
    {
        "site_code": "cerro-alto",
        "recorded_at": "2027-03-01T20:00:00Z",
        "source": "dimm",
        "seeing": "0.8",
    },
)


def test_percentile_nearest_rank_hand_computed() -> None:
    values = [600, 700, 800, 900, 1000, 1100, 1200, 1300, 1400, 1500]
    assert percentile_nearest_rank(values, 10) == 600
    assert percentile_nearest_rank(values, 50) == 1000
    assert percentile_nearest_rank(values, 90) == 1400
    assert percentile_nearest_rank([600, 800, 1000, 1200], 50) == 800
    assert percentile_nearest_rank([42], 90) == 42
    assert night_of("2027-03-02T02:00:00Z").isoformat() == "2027-03-01"
    assert night_of("2027-03-01T11:59:00Z").isoformat() == "2027-02-28"
    with raises_code(ValidationError, "percentile_of_empty"):
        percentile_nearest_rank([], 50)


def seed_night(store: Store) -> None:
    samples = (
        ("2027-03-01T20:00:00Z", "0.8", "3.0"),
        ("2027-03-01T22:00:00Z", "1.0", "5.0"),
        ("2027-03-02T00:00:00Z", "1.2", "7.0"),
        ("2027-03-02T02:00:00Z", "0.6", "1.0"),
    )
    for recorded_at, seeing, wind in samples:
        make_reading(store, recorded_at=recorded_at, wind_speed_ms=wind)
        make_iq(
            store,
            recorded_at=recorded_at,
            seeing=seeing,
            ellipticity="0.1",
            sky_brightness="21.5",
            extinction="0.15",
        )


def test_nightly_summary_hand_computed(site_store: Store) -> None:
    seed_night(site_store)
    summary = iq_reports.nightly_iq_summary(site_store, site_code="cerro-alto", night="2027-03-01")
    assert summary["ok"] is True and summary["readings"] == 4
    seeing = summary["seeing_milli_arcsec"]
    assert seeing == {"median": 800, "p10": 600, "p90": 1200, "min": 600, "max": 1200, "mean": 900}
    assert summary["median_seeing_arcsec"] == "0.8"
    assert summary["ellipticity_milli_median"] == 100
    assert summary["sky_brightness_milli_mag_median"] == 21500
    assert summary["extinction_milli_mag_median"] == 150
    below = summary["below_thresholds"]
    assert isinstance(below, list)
    assert [row["fraction_bps"] for row in below] == [2500, 5000, 10000]
    correlation = summary["seeing_wind_correlation"]
    assert isinstance(correlation, dict)
    assert correlation["pairs"] == 4
    assert correlation["correlation_milli"] == 1000
    assert correlation["correlation_squared_bps"] == 10000
    # Default night is the latest night with readings.
    latest = iq_reports.nightly_iq_summary(site_store, site_code="cerro-alto")
    assert latest["night"] == "2027-03-01"
    # A median ceiling below the median makes it a partial answer.
    over = iq_reports.nightly_iq_summary(
        site_store, site_code="cerro-alto", night="2027-03-01", max_median_seeing_milli=700
    )
    assert over["ok"] is False
    empty = iq_reports.nightly_iq_summary(site_store, site_code="cerro-alto", night="2027-03-05")
    assert empty["ok"] is False and empty["readings"] == 0
    assert iq_reports.latest_night_seeing(site_store) == {
        "last_night": "2027-03-01",
        "median_seeing_milli_arcsec": 800,
        "readings": 4,
    }


def test_correlation_known_dataset(site_store: Store) -> None:
    samples = (
        ("2027-03-03T20:00:00Z", "0.5", "1.0"),
        ("2027-03-03T21:00:00Z", "0.7", "2.0"),
        ("2027-03-03T22:00:00Z", "0.8", "3.0"),
        ("2027-03-03T23:00:00Z", "1.1", "4.0"),
    )
    for recorded_at, seeing, wind in samples:
        make_reading(store=site_store, recorded_at=recorded_at, wind_speed_ms=wind)
        make_iq(site_store, recorded_at=recorded_at, seeing=seeing)
    summary = iq_reports.nightly_iq_summary(site_store, site_code="cerro-alto", night="2027-03-03")
    correlation = summary["seeing_wind_correlation"]
    assert isinstance(correlation, dict)
    assert correlation["correlation_milli"] == 981
    assert correlation["correlation"] == "0.981"
    assert correlation["correlation_squared_bps"] == 9627
    assert correlation["mean_wind_speed_tenths"] == 25
    assert correlation["mean_seeing_milli_arcsec"] == 775


def test_iq_record_validation_and_links(site_store: Store) -> None:
    reading = make_reading(site_store)
    created = make_iq(
        site_store,
        telescope_code="tel-1",
        source="science-frame",
        environmental_reading_id=int(reading["id"]),
    )
    assert created["seeing_milli_arcsec"] == 800
    assert created["seeing_arcsec"] == "0.8"
    with raises_code(ConflictError, "image_quality_reading_exists"):
        make_iq(site_store, telescope_code="tel-1", source="science-frame")
    # Same instant, different source is a different measurement.
    make_iq(site_store, source="manual", seeing="0.9")
    with raises_code(ConflictError, "environmental_reading_mismatch"):
        make_iq(
            site_store,
            recorded_at="2027-03-01T21:00:00Z",
            environmental_reading_id=int(reading["id"]),
        )
    with raises_code(ValidationError, "fractional_milli", exit_code=2):
        make_iq(site_store, recorded_at="2027-03-01T22:00:00Z", seeing="0.8001")
    listed, total = image_quality.list_iq_readings(site_store, site_code="cerro-alto")
    assert total == 2 and listed[0]["source"] == "manual"
    shown = image_quality.get_iq_reading(site_store, int(created["id"]))
    assert shown["telescope_code"] == "tel-1"


def test_nightly_summary_custom_thresholds_and_sources(site_store: Store) -> None:
    samples = (
        ("2027-03-04T20:00:00Z", "0.6", "dimm"),
        ("2027-03-04T21:00:00Z", "0.9", "dimm"),
        ("2027-03-04T22:00:00Z", "1.4", "monitor"),
        ("2027-03-04T23:00:00Z", "1.4", "science-frame"),
        ("2027-03-05T00:00:00Z", "2.0", "manual"),
    )
    for recorded_at, seeing, source in samples:
        make_iq(site_store, recorded_at=recorded_at, seeing=seeing, source=source)
    summary = iq_reports.nightly_iq_summary(
        site_store,
        site_code="cerro-alto",
        night="2027-03-04",
        thresholds_milli=(700, 1400, 2100),
    )
    # Noon-to-noon: the after-midnight 2.0 arcsec sample belongs to
    # this night, giving seeing [600, 900, 1400, 1400, 2000].
    assert summary["readings"] == 5
    seeing = summary["seeing_milli_arcsec"]
    assert seeing == {
        "median": 1400,
        "p10": 600,
        "p90": 2000,
        "min": 600,
        "max": 2000,
        "mean": 1260,
    }
    assert summary["by_source"] == {
        "dimm": 2,
        "monitor": 1,
        "science-frame": 1,
        "manual": 1,
    }
    below = summary["below_thresholds"]
    assert isinstance(below, list)
    # Strictly below: the two 1400 samples do not count at 1400.
    assert [row["readings_below"] for row in below] == [1, 2, 5]
    assert [row["fraction_bps"] for row in below] == [2000, 4000, 10000]
    assert summary["ellipticity_milli_median"] is None
    correlation = summary["seeing_wind_correlation"]
    assert isinstance(correlation, dict)
    assert correlation["pairs"] == 0
    assert correlation["correlation_milli"] is None


def test_nightly_summary_telescope_scope_and_negative_correlation(
    site_store: Store,
) -> None:
    # Wind rising while seeing falls exactly linearly gives r = -1.
    samples = (
        ("2027-03-06T20:00:00Z", "1.2", "1.0"),
        ("2027-03-06T21:00:00Z", "1.0", "2.0"),
        ("2027-03-06T22:00:00Z", "0.8", "3.0"),
        ("2027-03-06T23:00:00Z", "0.6", "4.0"),
    )
    for recorded_at, seeing, wind in samples:
        make_reading(site_store, recorded_at=recorded_at, wind_speed_ms=wind)
        make_iq(site_store, recorded_at=recorded_at, seeing=seeing, telescope_code="tel-1")
    make_iq(site_store, recorded_at="2027-03-06T20:30:00Z", seeing="2.5", source="manual")
    scoped = iq_reports.nightly_iq_summary(
        site_store, site_code="cerro-alto", night="2027-03-06", telescope_code="tel-1"
    )
    assert scoped["readings"] == 4
    correlation = scoped["seeing_wind_correlation"]
    assert isinstance(correlation, dict)
    assert correlation["correlation_milli"] == -1000
    assert correlation["correlation"] == "-1"
    assert correlation["correlation_squared_bps"] == 10000
    unscoped = iq_reports.nightly_iq_summary(site_store, site_code="cerro-alto", night="2027-03-06")
    assert unscoped["readings"] == 5
    seeing = unscoped["seeing_milli_arcsec"]
    assert isinstance(seeing, dict) and seeing["max"] == 2500
