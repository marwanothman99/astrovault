"""Telemetry channels/readings and the alert lifecycle they drive."""

import pytest

from astrovault import alerts, telemetry, telemetry_reports
from astrovault.errors import ConflictError, StateError, ValidationError
from astrovault.safety_common import AssetScope
from astrovault.store import Store
from tests.conftest import ACTOR, call_with, raises_code

CHANNEL = {
    "code": "dome-temp",
    "scope": AssetScope("telescope", "tel-1"),
    "name": "Dome temperature",
    "unit": "celsius",
    "min_value": "-20",
    "max_value": "40",
    "warn_low": "0",
    "warn_high": "25",
    "crit_low": "-5",
    "crit_high": "30",
    "sampling_seconds": 60,
}


def make_channel(store: Store, code: str | None = None, **overrides: object) -> dict:
    if code is not None:
        overrides["code"] = code
    return call_with(store, telemetry.create_channel, CHANNEL, overrides)


def record(store: Store, recorded_at: str, value: str, **overrides: object) -> dict:
    defaults = {"channel_code": "dome-temp", "recorded_at": recorded_at, "value": value}
    return call_with(store, telemetry.record_reading, defaults, overrides)


def test_channel_creation_exact_units_and_listing(assets: Store) -> None:
    channel = make_channel(assets)
    assert channel["status"] == "active"
    assert channel["min_value_milli"] == -20_000 and channel["min_value"] == "-20"
    assert channel["warn_high_milli"] == 25_000 and channel["crit_low"] == "-5"
    assert telemetry.get_channel(assets, "dome-temp")["unit"] == "celsius"
    rows, total = telemetry.list_channels(assets, scope_type="telescope", unit="celsius")
    assert total == 1 and rows[0]["code"] == "dome-temp"
    rows, total = telemetry.list_channels(assets, scope_type="site")
    assert (rows, total) == ([], 0)


def test_channel_validation(assets: Store) -> None:
    with raises_code(ValidationError, "invalid_thresholds"):
        make_channel(assets, warn_high="35")  # above crit_high 30
    with raises_code(ValidationError, "invalid_thresholds"):
        make_channel(assets, min_value="40", max_value="40")
    with raises_code(ValidationError, "invalid_choice"):
        make_channel(assets, unit="furlongs")
    with raises_code(ValidationError, "blank_field"):
        make_channel(assets, min_value=None)
    with raises_code(ValidationError, "ambiguous_quantity"):
        make_channel(assets, min_value_milli=-20_000)
    with raises_code(ValidationError, "out_of_range"):
        make_channel(assets, sampling_seconds=0)
    make_channel(assets)
    with raises_code(ConflictError, "telemetry_channel_exists"):
        make_channel(assets)
    with raises_code(Exception, "telescope_not_found"):
        make_channel(assets, "other-chan", scope=AssetScope("telescope", "ghost-1"))


def test_reading_breach_levels_and_quality(assets: Store) -> None:
    make_channel(assets)
    at_warn = record(assets, "2027-03-01T20:00:00Z", "25")
    assert at_warn["breach_level"] == "none" and at_warn["quality"] == "good"
    assert at_warn["alert_code"] is None
    warn = record(assets, "2027-03-01T20:01:00Z", "25.001")
    assert warn["breach_level"] == "warn" and warn["quality"] == "suspect"
    assert warn["alert_created"] is True and warn["alert_code"].endswith("-warn")
    crit = record(assets, "2027-03-01T20:02:00Z", "-5.5")
    assert crit["breach_level"] == "crit" and crit["value_milli"] == -5500
    bad = record(assets, "2027-03-01T20:03:00Z", "39", quality="bad")
    assert bad["breach_level"] == "crit" and bad["quality"] == "bad"
    assert bad["alert_code"] is None  # bad data never alerts
    suspect = record(assets, "2027-03-01T20:04:00Z", "10", quality="suspect")
    assert suspect["quality"] == "suspect" and suspect["breach_level"] == "none"


def test_reading_refusals(assets: Store) -> None:
    make_channel(assets)
    with raises_code(ValidationError, "telemetry_value_out_of_range", 2):
        record(assets, "2027-03-01T20:00:00Z", "40.001")
    with raises_code(ValidationError, "telemetry_value_out_of_range"):
        record(assets, "2027-03-01T20:00:00Z", "-20.001")
    edge = record(assets, "2027-03-01T20:00:00Z", "40")
    assert edge["value"] == "40"
    with raises_code(ConflictError, "telemetry_reading_exists"):
        record(assets, "2027-03-01T20:00:00Z", "10")
    with raises_code(ValidationError, "invalid_choice"):
        record(assets, "2027-03-01T20:01:00Z", "10", quality="meh")
    with raises_code(Exception, "telemetry_channel_not_found"):
        record(assets, "2027-03-01T20:01:00Z", "10", channel_code="ghost-1")
    telemetry.set_channel_status(assets, actor=ACTOR, code="dome-temp", status="retired")
    with raises_code(StateError, "telemetry_channel_retired"):
        record(assets, "2027-03-01T20:02:00Z", "10")
    telemetry.set_channel_status(assets, actor=ACTOR, code="dome-temp", status="active")
    assert record(assets, "2027-03-01T20:02:00Z", "10")["breach_level"] == "none"


def test_alert_dedupe_acknowledge_resolve_reopen(assets: Store) -> None:
    make_channel(assets)
    first = record(assets, "2027-03-01T20:01:00Z", "26")
    second = record(assets, "2027-03-01T20:02:00Z", "27")
    assert second["alert_code"] == first["alert_code"] and second["alert_created"] is False
    alert = alerts.get_alert(assets, first["alert_code"])
    assert alert["breach_count"] == 2 and alert["last_value"] == "27"
    assert alert["opened_at"] == "2027-03-01T20:01:00Z"
    assert alert["last_seen_at"] == "2027-03-01T20:02:00Z"
    # Out-of-order earlier breach moves opened_at, not last_seen.
    record(assets, "2027-03-01T20:00:00Z", "28")
    alert = alerts.get_alert(assets, first["alert_code"])
    assert alert["breach_count"] == 3 and alert["opened_at"] == "2027-03-01T20:00:00Z"
    assert alert["last_value_milli"] == 27_000
    acked = alerts.acknowledge_alert(assets, actor="night-op", code=alert["code"])
    assert acked["status"] == "acknowledged" and acked["acknowledged_by"] == "night-op"
    with raises_code(StateError, "alert_already_acknowledged"):
        alerts.acknowledge_alert(assets, actor="other", code=alert["code"])
    # A breach while acknowledged still dedupes onto the same alert.
    assert record(assets, "2027-03-01T20:03:00Z", "26")["alert_code"] == alert["code"]
    with raises_code(ValidationError, "blank_field"):
        alerts.resolve_alert(assets, actor=ACTOR, code=alert["code"], resolution=" ")
    resolved = alerts.resolve_alert(
        assets, actor=ACTOR, code=alert["code"], resolution="ventilation restored"
    )
    assert resolved["status"] == "resolved" and resolved["resolved_at"]
    with raises_code(StateError, "alert_resolved"):
        alerts.resolve_alert(assets, actor=ACTOR, code=alert["code"], resolution="again")
    with raises_code(StateError, "alert_resolved"):
        alerts.acknowledge_alert(assets, actor=ACTOR, code=alert["code"])
    reopened = record(assets, "2027-03-01T20:04:00Z", "26")
    assert reopened["alert_created"] is True and reopened["alert_code"] != alert["code"]
    rows, total = alerts.list_alerts(assets, channel_code="dome-temp", severity="warn")
    assert total == 2 and {row["status"] for row in rows} == {"resolved", "open"}


def test_crit_alert_engages_interlock_explicitly(assets: Store) -> None:
    make_channel(assets)
    warn = record(assets, "2027-03-01T20:01:00Z", "26")
    with raises_code(StateError, "alert_not_critical"):
        alerts.engage_interlock_for_alert(
            assets, actor=ACTOR, code=warn["alert_code"], interlock_code="hold-1"
        )
    crit = record(assets, "2027-03-01T20:02:00Z", "31")
    # Ingest alone engaged nothing.
    assert assets.query_one("SELECT COUNT(*) AS n FROM safety_interlocks")["n"] == 0
    result = alerts.engage_interlock_for_alert(
        assets, actor=ACTOR, code=crit["alert_code"], interlock_code="hold-1"
    )
    assert result["interlock_code"] == "hold-1"
    assert result["interlock"]["scope_type"] == "telescope"
    assert result["interlock"]["scope_code"] == "tel-1"
    assert result["interlock"]["status"] == "engaged"
    alerts.resolve_alert(assets, actor=ACTOR, code=crit["alert_code"], resolution="cooled")
    with raises_code(StateError, "alert_resolved"):
        alerts.engage_interlock_for_alert(
            assets, actor=ACTOR, code=crit["alert_code"], interlock_code="hold-2"
        )


def test_latest_aggregate_and_stale(assets: Store) -> None:
    make_channel(assets)
    make_channel(assets, "humidity", name="Humidity", unit="percent", sampling_seconds=300)
    # Values 10, 20, 25.001 (warn), 31 (crit): sum 86.001, mean 21.50025
    # -> 21500 milli (86_001 / 4 = 21500.25, half-even down).
    record(assets, "2027-03-01T20:00:00Z", "10")
    record(assets, "2027-03-01T20:01:00Z", "20")
    record(assets, "2027-03-01T20:02:00Z", "25.001")
    record(assets, "2027-03-01T20:03:00Z", "31")
    rows, total = telemetry_reports.latest_readings(assets)
    assert total == 1 and rows[0]["value"] == "31"
    rows, _ = telemetry_reports.latest_readings(assets, "dome-temp")
    assert rows[0]["recorded_at"] == "2027-03-01T20:03:00Z"
    with raises_code(Exception, "telemetry_channel_not_found"):
        telemetry_reports.latest_readings(assets, "ghost-1")
    agg = telemetry_reports.aggregate_readings(assets, channel_code="dome-temp")
    assert agg["count"] == 4 and agg["sum_milli"] == 86_001
    assert agg["min_milli"] == 10_000 and agg["max_milli"] == 31_000
    assert agg["mean_milli"] == 21_500 and agg["mean_value"] == "21.5"
    assert agg["warn_breaches"] == 1 and agg["crit_breaches"] == 1
    assert agg["quality_counts"] == {"good": 2, "suspect": 2, "bad": 0}
    windowed = telemetry_reports.aggregate_readings(
        assets, channel_code="dome-temp", from_date="2027-03-02", to_date="2027-03-02"
    )
    assert windowed["count"] == 0 and windowed["mean_milli"] is None
    assert windowed["min_value"] is None
    # dome-temp sampling 60s: stale after 180s; humidity never reported.
    fresh = telemetry_reports.stale_channels(assets, as_of="2027-03-01T20:05:59Z")
    assert [c["channel_code"] for c in fresh["channels"]] == ["humidity"]
    stale = telemetry_reports.stale_channels(assets, as_of="2027-03-01T20:06:01Z")
    assert stale["stale_count"] == 2
    dome = next(c for c in stale["channels"] if c["channel_code"] == "dome-temp")
    assert dome["age_seconds"] == 181 and dome["stale_after_seconds"] == 180
    page = telemetry_reports.stale_channels(assets, as_of="2027-03-01T20:06:01Z", limit=1)
    assert page["stale_count"] == 2 and len(page["channels"]) == 1


def test_mean_half_even_ties(assets: Store) -> None:
    make_channel(assets)
    # milli values 1 and 2: mean 1.5 -> 2 (even); then 1,2,2,3 later set.
    record(assets, "2027-03-01T20:00:00Z", "0.001")
    record(assets, "2027-03-01T20:01:00Z", "0.002")
    agg = telemetry_reports.aggregate_readings(assets, channel_code="dome-temp")
    assert agg["mean_milli"] == 2
    record(assets, "2027-03-01T20:02:00Z", "0.002")
    record(assets, "2027-03-01T20:03:00Z", "0.003")
    agg = telemetry_reports.aggregate_readings(assets, channel_code="dome-temp")
    assert agg["sum_milli"] == 8 and agg["mean_milli"] == 2


def test_readings_list_filters(assets: Store) -> None:
    make_channel(assets)
    record(assets, "2027-03-01T20:00:00Z", "10")
    record(assets, "2027-03-01T20:01:00Z", "31")
    rows, total = telemetry.list_readings(assets, channel_code="dome-temp")
    assert total == 2 and rows[0]["value"] == "31"  # newest first
    rows, total = telemetry.list_readings(assets, breach_level="crit")
    assert total == 1 and rows[0]["quality"] == "suspect"
    with raises_code(Exception, "telemetry_channel_not_found"):
        telemetry.list_readings(assets, channel_code="ghost-1")


@pytest.mark.parametrize("value", ["1.0001", "abc"])
def test_fractional_milli_refused(assets: Store, value: str) -> None:
    make_channel(assets)
    with raises_code(
        ValidationError, "fractional_milli" if value[0].isdigit() else "invalid_decimal"
    ):
        record(assets, "2027-03-01T20:00:00Z", value)
