import pytest

from astrovault import errors
from astrovault.conditions import latest_readings_per_site, list_readings, record_reading
from astrovault.site_thresholds import (
    ensure_conditions_allow_start,
    evaluate_conditions,
    get_site_thresholds,
    set_site_thresholds,
)
from astrovault.sites import create_site
from astrovault.store import Store
from tests.conftest import ACTOR
from tests.test_maintenance import seed_assets

EVENING = "2027-03-01T20:00:00Z"


def record(store: Store, **overrides: object) -> dict:
    kwargs: dict[str, object] = {
        "actor": ACTOR,
        "site_code": "cerro-alto",
        "recorded_at": EVENING,
        "temperature_c": "8.5",
        "humidity_percent": 40,
        "wind_speed_ms": "6.2",
        "wind_direction_deg": 270,
        "pressure_hpa": "780.4",
    }
    kwargs.update(overrides)
    return record_reading(store, **kwargs)  # type: ignore[arg-type]


def test_record_reading_exact_tenths(store: Store) -> None:
    seed_assets(store)
    reading = record(store, seeing_arcsec="1.25", cloud_cover_percent=10)
    assert reading["temperature_tenths"] == 85 and reading["temperature_c"] == "8.5"
    assert reading["wind_speed_tenths"] == 62 and reading["wind_speed_ms"] == "6.2"
    assert reading["pressure_tenths"] == 7804 and reading["pressure_hpa"] == "780.4"
    assert reading["seeing_milli_arcsec"] == 1250 and reading["seeing_arcsec"] == "1.25"
    with pytest.raises(errors.ConflictError) as caught:
        record(store)
    assert caught.value.code == "environmental_reading_exists"
    with pytest.raises(errors.ValidationError) as caught:  # fraction of a tenth refused
        record(store, recorded_at="2027-03-01T21:00:00Z", wind_speed_ms="6.25")
    assert caught.value.code == "fractional_tenths"
    with pytest.raises(errors.ValidationError):
        record(store, recorded_at="2027-03-01T21:00:30Z")  # not minute-aligned
    with pytest.raises(errors.ValidationError):
        record(store, recorded_at="2027-03-01T22:00:00Z", humidity_percent=101)
    with pytest.raises(errors.ValidationError):
        record(store, recorded_at="2027-03-01T22:00:00Z", wind_direction_deg=360)
    with pytest.raises(errors.NotFoundError):
        record(store, site_code="nowhere")
    rows, total = list_readings(store, site_code="cerro-alto")
    assert total == 1 and rows[0]["id"] == reading["id"]


def test_latest_reading_per_site(store: Store) -> None:
    seed_assets(store)
    create_site(
        store,
        actor=ACTOR,
        code="puna",
        name="Puna",
        latitude_deg=-24.0,
        longitude_deg=-67.0,
        elevation_m=4800.0,
    )
    record(store)
    record(store, recorded_at="2027-03-01T21:00:00Z", wind_speed_ms="9")
    rows, total = latest_readings_per_site(store)
    assert total == 2
    by_site = {row["site_code"]: row for row in rows}
    assert by_site["cerro-alto"]["wind_speed_ms"] == "9"
    assert by_site["puna"]["id"] is None  # no reading yet, still listed


def test_thresholds_defaults_and_configuration(store: Store) -> None:
    seed_assets(store)
    defaults = get_site_thresholds(store, "cerro-alto")
    assert defaults["configured"] is False
    assert defaults["max_wind_ms"] == "15" and defaults["max_humidity_percent"] == 85
    configured = set_site_thresholds(
        store,
        actor=ACTOR,
        site_code="cerro-alto",
        max_wind_ms="12.5",
        max_humidity_percent=70,
        min_temperature_c="-5",
        max_temperature_c="25",
        max_reading_age_minutes=60,
    )
    assert configured["configured"] is True and configured["max_wind_tenths"] == 125
    assert get_site_thresholds(store, "cerro-alto")["min_temperature_c"] == "-5"
    with pytest.raises(errors.ValidationError) as caught:
        set_site_thresholds(
            store,
            actor=ACTOR,
            site_code="cerro-alto",
            max_wind_ms="10",
            max_humidity_percent=70,
            min_temperature_c="25",
            max_temperature_c="-5",
        )
    assert caught.value.code == "invalid_threshold_range"
    with pytest.raises(errors.NotFoundError):
        get_site_thresholds(store, "nowhere")


def test_evaluate_safe_unsafe_unknown(store: Store) -> None:
    seed_assets(store)
    unknown = evaluate_conditions(store, "cerro-alto", at="2027-03-01T20:30:00Z")
    assert unknown["status"] == "unknown" and unknown["reason"] == "no_reading"
    assert unknown["safe"] is False
    # Exactly at every default limit is safe; one tenth over wind is not.
    record(store, temperature_c="-10", humidity_percent=85, wind_speed_ms="15")
    safe = evaluate_conditions(store, "cerro-alto", at="2027-03-01T20:30:00Z")
    assert safe["status"] == "safe" and safe["safe"] is True and safe["age_minutes"] == 30
    record(
        store,
        recorded_at="2027-03-01T21:00:00Z",
        wind_speed_ms="15.1",
        humidity_percent=86,
        temperature_c="-10.1",
    )
    unsafe = evaluate_conditions(store, "cerro-alto", at="2027-03-01T21:05:00Z")
    assert unsafe["status"] == "unsafe"
    breaches = unsafe["breaches"]
    assert isinstance(breaches, list)
    assert [(b["threshold"], b["limit"], b["observed"]) for b in breaches] == [
        ("wind_speed_ms", "15", "15.1"),
        ("humidity_percent", "85", "86"),
        ("min_temperature_c", "-10", "-10.1"),
    ]
    # Four hours later the same reading is stale: unknown, not unsafe.
    stale = evaluate_conditions(store, "cerro-alto", at="2027-03-02T01:01:00Z")
    assert stale["status"] == "unknown" and stale["reason"] == "stale_reading"
    assert stale["age_minutes"] == 241
    # A future reading is not used for an earlier evaluation.
    early = evaluate_conditions(store, "cerro-alto", at="2027-03-01T19:00:00Z")
    assert early["reason"] == "no_reading"


def test_ensure_conditions_allow_start(store: Store) -> None:
    seed_assets(store)
    # Unknown warns but does not block.
    evaluation = ensure_conditions_allow_start(store, "cerro-alto")
    assert evaluation["status"] == "unknown"
    record(store, recorded_at="2999-01-01T00:00:00Z", wind_speed_ms="30")
    # The far-future reading is not the latest for a start now.
    assert ensure_conditions_allow_start(store, "cerro-alto")["status"] == "unknown"
    from astrovault.validation import format_datetime, utc_now

    now = utc_now().replace(second=0, microsecond=0)
    record(store, recorded_at=format_datetime(now), wind_speed_ms="30")
    with pytest.raises(errors.ConflictError) as caught:
        ensure_conditions_allow_start(store, "cerro-alto")
    assert caught.value.code == "conditions_unsafe"
    assert "wind_speed_ms 30" in caught.value.message
    with pytest.raises(errors.ValidationError):  # blank override is not an override
        ensure_conditions_allow_start(store, "cerro-alto", override_reason="  ")
    allowed = ensure_conditions_allow_start(
        store, "cerro-alto", override_reason="dome already open, crew present"
    )
    assert allowed["status"] == "unsafe"
    assert allowed["override_reason"] == "dome already open, crew present"
