"""Facilities: enclosures, power, outages (migration 17).

Hand-computed expectations: load shares are floored basis points
(2000/3000 W is 6666 bps), slew estimates are shortest-arc ceiling
seconds, and outage duration/interrupted runs derive from overlap.
"""

from pathlib import Path

import pytest

from astrovault import enclosure_events, enclosures, interlocks, outages, power
from astrovault.errors import ConflictError, StateError, ValidationError
from astrovault.safety_common import AssetScope
from astrovault.store import Store
from tests.conftest import (
    ACTOR,
    make_instrument,
    make_reading,
    make_site,
    make_telescope,
    raises_code,
    store_at_latest,
    store_at_schema,
    table_names,
)

NIGHT = "2027-03-01T20:00:00Z"


def seed_site(store: Store) -> None:
    with store.transaction():
        make_site(store)
        make_telescope(store)
        make_instrument(store)


def make_enclosure(store: Store, code: str = "dome-1", **overrides: object) -> dict:
    values: dict[str, object] = {
        "actor": ACTOR,
        "code": code,
        "site_code": "cerro-alto",
        "telescope_code": "tel-1",
        "kind": "dome",
        "slew_rate_milli_deg_per_sec": 1000,
    }
    values.update(overrides)
    return enclosures.create_enclosure(store, **values)  # type: ignore[arg-type]


def event(store: Store, verb: str, at: str, code: str = "dome-1", **kwargs: object) -> dict:
    return enclosure_events.record_enclosure_event(
        store,
        actor=ACTOR,
        code=code,
        event=verb,
        at=at,
        **kwargs,  # type: ignore[arg-type]
    )


def test_enclosure_lifecycle_and_derived_state(store: Store) -> None:
    seed_site(store)
    created = make_enclosure(store)
    assert created["shutter_state"] == "unknown"
    assert created["fault_active"] is False
    # Closing from unknown establishes the closed state.
    closed = event(store, "close", "2027-03-01T19:00:00Z")
    assert closed["shutter_state"] == "closed"
    with raises_code(StateError, "enclosure_already_closed", exit_code=1):
        event(store, "close", "2027-03-01T19:05:00Z")
    make_reading(store)  # safe conditions at 20:00
    opened = event(store, "open", NIGHT, azimuth_milli_deg=350_000)
    assert opened["shutter_state"] == "open"
    assert opened["conditions_status"] == "safe"
    with raises_code(StateError, "enclosure_already_open"):
        event(store, "open", "2027-03-01T20:01:00Z")
    # Shortest arc across north: 350 -> 10 degrees is 20 degrees, and at
    # 1 degree/s the ceiling estimate is exactly 20 seconds.
    rotated = event(store, "rotate", "2027-03-01T20:05:00Z", azimuth_milli_deg=10_000)
    assert rotated["slew_milli_deg"] == 20_000
    assert rotated["estimated_slew_seconds"] == 20
    shown = enclosures.get_enclosure(store, "dome-1")
    assert shown["current_azimuth_milli_deg"] == 10_000
    assert shown["last_event"] == "rotate"
    rows, total = enclosure_events.list_enclosure_events(
        store, enclosure_code="dome-1", event="rotate"
    )
    assert total == 1 and rows[0]["azimuth_milli_deg"] == 10_000
    listed, total = enclosures.list_enclosures(store, site_code="cerro-alto", kind="dome")
    assert total == 1 and listed[0]["shutter_state"] == "open"
    # Status lifecycle: maintenance may still rotate/close, never open.
    enclosures.set_enclosure_status(store, actor=ACTOR, code="dome-1", status="maintenance")
    assert event(store, "rotate", "2027-03-01T20:10:00Z", azimuth_milli_deg=20_000)
    event(store, "close", "2027-03-01T20:15:00Z")
    with raises_code(StateError, "enclosure_not_operational"):
        event(store, "open", "2027-03-01T20:20:00Z")
    enclosures.set_enclosure_status(store, actor=ACTOR, code="dome-1", status="decommissioned")
    with raises_code(StateError, "invalid_transition"):
        enclosures.set_enclosure_status(store, actor=ACTOR, code="dome-1", status="operational")


def test_enclosure_create_validation(store: Store) -> None:
    seed_site(store)
    make_site(store, "other-site")
    with raises_code(ConflictError, "telescope_site_mismatch"):
        make_enclosure(store, site_code="other-site")
    with raises_code(ValidationError, "invalid_slew_rate", exit_code=2):
        make_enclosure(store, slew_rate_milli_deg_per_sec=0)
    make_enclosure(store)
    with raises_code(ConflictError, "enclosure_exists"):
        make_enclosure(store)
    # Open-air: no shutter, slew may be zero, fault/cleared still record.
    open_air = make_enclosure(
        store, "pad-1", kind="open-air", telescope_code=None, slew_rate_milli_deg_per_sec=0
    )
    assert open_air["shutter_state"] == "open-air"
    with raises_code(StateError, "enclosure_no_shutter"):
        event(store, "open", NIGHT, code="pad-1")
    fault = event(store, "fault", NIGHT, code="pad-1", reason="drive controller offline")
    assert fault["fault_active"] is True
    cleared = event(
        store, "cleared", "2027-03-01T21:00:00Z", code="pad-1", reason="controller replaced"
    )
    assert cleared["fault_active"] is False


def test_open_gated_by_interlock_and_conditions(store: Store) -> None:
    seed_site(store)
    make_enclosure(store)
    event(store, "close", "2027-03-01T19:00:00Z")
    interlocks.engage_interlock(
        store,
        actor="safety-lead",
        code="hold-1",
        scope=AssetScope("telescope", "tel-1"),
        interlock_type="manual-hold",
        reason="mirror cover inspection",
    )
    with raises_code(ConflictError, "safety_interlock_engaged", exit_code=1):
        event(store, "open", NIGHT)
    interlocks.release_interlock(store, actor=ACTOR, code="hold-1", reason="inspection done")
    # Unsafe conditions (wind 20 m/s over the 15 m/s default) block open.
    make_reading(store, recorded_at="2027-03-01T19:55:00Z", wind_speed_ms="20.0")
    with raises_code(ConflictError, "conditions_unsafe"):
        event(store, "open", NIGHT)
    # A later safe reading clears the gate.
    make_reading(store, recorded_at="2027-03-01T20:30:00Z")
    opened = event(store, "open", "2027-03-01T20:35:00Z")
    assert opened["conditions_status"] == "safe"
    # Site-scoped interlock also blocks; close still always allowed.
    interlocks.engage_interlock(
        store,
        actor="safety-lead",
        code="hold-2",
        scope=AssetScope("site", "cerro-alto"),
        interlock_type="wind-limit",
        reason="gust front",
    )
    closed = event(store, "close", "2027-03-01T21:00:00Z")
    assert closed["shutter_state"] == "closed"
    with raises_code(ConflictError, "safety_interlock_engaged"):
        event(store, "open", "2027-03-01T21:05:00Z")


def test_open_with_unknown_conditions_allowed_and_flagged(store: Store) -> None:
    seed_site(store)
    make_enclosure(store)
    opened = event(store, "open", NIGHT)  # no reading at all
    assert opened["conditions_status"] == "unknown"
    assert opened["shutter_state"] == "open"


def test_fault_blocks_open_and_rotate_until_cleared(store: Store) -> None:
    seed_site(store)
    make_enclosure(store)
    make_reading(store)
    event(store, "open", NIGHT, azimuth_milli_deg=180_000)
    with raises_code(ValidationError, "blank_field", exit_code=2):
        event(store, "fault", "2027-03-01T20:05:00Z", reason=" ")
    event(store, "fault", "2027-03-01T20:05:00Z", reason="shutter motor stall")
    with raises_code(StateError, "enclosure_fault_active"):
        event(store, "fault", "2027-03-01T20:06:00Z", reason="again")
    with raises_code(StateError, "enclosure_fault_active"):
        event(store, "rotate", "2027-03-01T20:07:00Z", azimuth_milli_deg=190_000)
    event(store, "close", "2027-03-01T20:10:00Z")  # close always allowed
    with raises_code(StateError, "enclosure_fault_active"):
        event(store, "open", "2027-03-01T20:15:00Z")
    event(store, "cleared", "2027-03-01T20:20:00Z", reason="motor replaced")
    with raises_code(StateError, "enclosure_no_active_fault"):
        event(store, "cleared", "2027-03-01T20:21:00Z", reason="again")
    assert event(store, "open", "2027-03-01T20:25:00Z")["shutter_state"] == "open"


def test_event_order_and_shape_validation(store: Store) -> None:
    seed_site(store)
    make_enclosure(store)
    event(store, "close", NIGHT)
    with raises_code(ConflictError, "enclosure_event_out_of_order"):
        event(store, "open", "2027-03-01T19:00:00Z")
    with raises_code(ValidationError, "azimuth_required", exit_code=2):
        event(store, "rotate", "2027-03-01T20:05:00Z")
    with raises_code(ValidationError, "out_of_range"):
        event(store, "rotate", "2027-03-01T20:05:00Z", azimuth_milli_deg=360_000)
    with raises_code(StateError, "enclosure_not_open"):
        event(store, "rotate", "2027-03-01T20:05:00Z", azimuth_milli_deg=10_000)
    with raises_code(ValidationError, "invalid_choice"):
        event(store, "explode", "2027-03-01T20:05:00Z")


def make_power(store: Store, code: str = "grid-1", **overrides: object) -> dict:
    values: dict[str, object] = {
        "actor": ACTOR,
        "code": code,
        "site_code": "cerro-alto",
        "kind": "grid",
        "capacity_watts": 3000,
    }
    values.update(overrides)
    return power.create_power_system(store, **values)  # type: ignore[arg-type]


def power_reading(store: Store, at: str, load: int, code: str = "grid-1") -> dict:
    return power.record_power_reading(
        store,
        actor=ACTOR,
        power_system_code=code,
        recorded_at=at,
        load_watts=load,
        voltage_tenths=2300,
        frequency_milli_hz=50_000,
    )


def test_power_load_report_hand_computed(store: Store) -> None:
    seed_site(store)
    make_power(store)
    make_power(store, "ups-1", kind="ups", capacity_watts=1000)
    reading = power_reading(store, NIGHT, 2000)
    assert reading["load_bps"] == 6666  # floor(2000 * 10000 / 3000)
    assert reading["overloaded"] is False
    with raises_code(ConflictError, "power_reading_exists"):
        power_reading(store, NIGHT, 2100)
    report = power.power_load_report(store, site_code="cerro-alto")
    assert report["ok"] is True
    assert report["without_reading_count"] == 1  # ups-1 has no reading
    assert report["total_capacity_watts"] == 4000
    assert report["total_load_watts"] == 2000
    # Overload is recorded, then the report fails with negative headroom.
    overloaded = power_reading(store, "2027-03-01T21:00:00Z", 3300)
    assert overloaded["load_bps"] == 11000
    assert overloaded["overloaded"] is True
    report = power.power_load_report(store)
    assert report["ok"] is False
    assert report["overloaded_systems"] == ["grid-1"]
    row = report["records"][0]  # type: ignore[index]
    assert row["headroom_watts"] == -300
    # At an earlier instant the latest reading was still within capacity.
    earlier = power.power_load_report(store, at="2027-03-01T20:30:00Z")
    assert earlier["ok"] is True
    rows, total = power.list_power_readings(store, power_system_code="grid-1")
    assert total == 2 and rows[0]["load_watts"] == 3300
    listed, total = power.list_power_systems(store, kind="ups")
    assert total == 1 and listed[0]["code"] == "ups-1"
    power.set_power_system_status(store, actor=ACTOR, code="ups-1", status="decommissioned")
    with raises_code(StateError, "power_system_decommissioned"):
        power_reading(store, NIGHT, 10, code="ups-1")


def test_outage_duration_and_interrupted_runs(run_with_target: Store) -> None:
    store = run_with_target  # run-1 on tel-1, 2027-03-01 20:00-23:00
    make_power(store)
    make_site(store, "other-site")
    make_power(store, "grid-2", site_code="other-site")
    with raises_code(ConflictError, "power_system_site_mismatch"):
        outages.create_outage(
            store,
            actor=ACTOR,
            code="out-0",
            site_code="cerro-alto",
            started_at="2027-03-01T21:00:00Z",
            cause="grid-failure",
            power_system_codes=("grid-2",),
        )
    with raises_code(ValidationError, "invalid_time_window", exit_code=2):
        outages.create_outage(
            store,
            actor=ACTOR,
            code="out-0",
            site_code="cerro-alto",
            started_at="2027-03-01T21:00:00Z",
            ended_at="2027-03-01T21:00:00Z",
            cause="grid-failure",
        )
    created = outages.create_outage(
        store,
        actor=ACTOR,
        code="out-1",
        site_code="cerro-alto",
        started_at="2027-03-01T21:00:00Z",
        cause="grid-failure",
        power_system_codes=("grid-1", "grid-1"),
    )
    assert created["status"] == "ongoing"
    assert created["affected_power_systems"] == ["grid-1"]
    assert created["interrupted_run_count"] == 1
    assert created["interrupted_runs"][0]["code"] == "run-1"
    ongoing = outages.get_outage(store, "out-1", as_of="2027-03-01T22:30:00Z")
    assert ongoing["duration_minutes"] == 90
    ended = outages.end_outage(store, actor=ACTOR, code="out-1", ended_at="2027-03-01T23:30:00Z")
    assert ended["status"] == "ended"
    assert ended["duration_minutes"] == 150
    assert ended["duration_as_of"] is None
    with raises_code(StateError, "outage_already_ended"):
        outages.end_outage(store, actor=ACTOR, code="out-1")
    # An outage after the run interrupts nothing; adjacency is not overlap.
    later = outages.create_outage(
        store,
        actor=ACTOR,
        code="out-2",
        site_code="cerro-alto",
        started_at="2027-03-01T23:00:00Z",
        ended_at="2027-03-02T01:00:00Z",
        cause="planned-maintenance",
    )
    assert later["interrupted_run_count"] == 0
    assert later["duration_minutes"] == 120
    rows, total = outages.list_outages(store, site_code="cerro-alto")
    assert total == 2 and rows[0]["code"] == "out-1"


def test_migration_17_upgrades_v016_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "v016.db"
    with store_at_schema(path, monkeypatch, 16) as store:
        assert store.schema_version() == 16
        make_site(store)
    with store_at_latest(path, monkeypatch) as store:
        assert store.schema_version() == 17
        assert {
            "enclosures",
            "enclosure_events",
            "power_systems",
            "power_readings",
            "outage_events",
            "outage_affected_systems",
            "cooling_systems",
            "cooling_readings",
            "network_links",
            "link_checks",
        } <= table_names(store)
        created = make_enclosure(store, telescope_code=None)
        assert created["site_code"] == "cerro-alto"
