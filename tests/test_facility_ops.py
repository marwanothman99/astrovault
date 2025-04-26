"""Facilities: cooling deviation, network SLA/transfer, readiness.

Hand-computed expectations: out-of-band minutes follow the documented
sampling-interval estimate, SLA availability is floored basis points
(2 of 3 checks is 6666), and transfer seconds are exact ceilings.
"""

from astrovault import cooling, facility, network, network_transfer, products
from astrovault.archive import withdraw_product
from astrovault.errors import ConflictError, StateError, ValidationError
from astrovault.metrics import metrics
from astrovault.store import Store
from tests.conftest import (
    ACTOR,
    make_reading,
    make_site,
    raises_code,
)
from tests.test_facilities import event, make_enclosure, make_power, power_reading, seed_site

NIGHT = "2027-03-01T20:00:00Z"


def make_cooling(store: Store, code: str = "hvac-1", **overrides: object) -> dict:
    values: dict[str, object] = {
        "actor": ACTOR,
        "code": code,
        "site_code": "cerro-alto",
        "kind": "hvac",
        "setpoint_c": "18.0",
        "tolerance_c": "1.0",
    }
    values.update(overrides)
    return cooling.create_cooling_system(store, **values)  # type: ignore[arg-type]


def cooling_reading(store: Store, at: str, temperature: str, code: str = "hvac-1") -> dict:
    return cooling.record_cooling_reading(
        store,
        actor=ACTOR,
        cooling_system_code=code,
        recorded_at=at,
        temperature_c=temperature,
    )


def test_cooling_scope_and_setpoint_exactness(store: Store) -> None:
    seed_site(store)
    with raises_code(ValidationError, "cooling_scope_required", exit_code=2):
        make_cooling(store, site_code=None)
    with raises_code(ValidationError, "cooling_scope_required"):
        make_cooling(store, instrument_code="cam-1")
    with raises_code(ValidationError, "fractional_tenths"):
        make_cooling(store, setpoint_c="18.05")
    created = make_cooling(store)
    assert created["setpoint_tenths_c"] == 180
    assert created["setpoint_c"] == "18"
    assert created["tolerance_tenths_c"] == 10
    cryo = make_cooling(
        store,
        "cryo-1",
        site_code=None,
        instrument_code="cam-1",
        kind="cryocooler",
        setpoint_c="-110.5",
        tolerance_c=None,
    )
    assert cryo["setpoint_tenths_c"] == -1105
    assert cryo["tolerance_tenths_c"] == 10  # declared default
    listed, total = cooling.list_cooling_systems(store, instrument_code="cam-1")
    assert total == 1 and listed[0]["code"] == "cryo-1"
    # Exactly at tolerance is in band; one tenth beyond is out.
    at_limit = cooling_reading(store, NIGHT, "19.0")
    assert at_limit["deviation_tenths_c"] == 10
    assert at_limit["out_of_band"] is False
    beyond = cooling_reading(store, "2027-03-01T20:10:00Z", "19.1")
    assert beyond["out_of_band"] is True
    with raises_code(ConflictError, "cooling_reading_exists"):
        cooling_reading(store, NIGHT, "18.0")
    cooling.set_cooling_system_status(store, actor=ACTOR, code="hvac-1", status="decommissioned")
    with raises_code(StateError, "cooling_system_decommissioned"):
        cooling_reading(store, "2027-03-01T21:00:00Z", "18.0")


def test_cooling_deviation_report_hand_computed(store: Store) -> None:
    seed_site(store)
    make_cooling(store)
    # Deviations: +20 (out), +20 (out), 0 (in), -20 (out, last in range).
    cooling_reading(store, "2027-03-01T20:00:00Z", "20.0")
    cooling_reading(store, "2027-03-01T20:10:00Z", "20.0")
    cooling_reading(store, "2027-03-01T20:30:00Z", "18.0")
    cooling_reading(store, "2027-03-01T20:40:00Z", "16.0")
    report = cooling.cooling_deviation_report(store, cooling_system_code="hvac-1")
    assert report["ok"] is False
    assert report["out_of_band_readings"] == 3
    # Sampling-interval estimate: 20:00->20:10 (10) + 20:10->20:30 (20)
    # + final reading contributes 0 = 30 minutes.
    assert report["out_of_band_minutes_estimate"] == 30
    row = report["records"][0]  # type: ignore[index]
    assert row["readings_in_range"] == 4
    assert row["mean_deviation_tenths_c"] == 5  # (20+20+0-20)/4
    assert row["max_abs_deviation_tenths_c"] == 20
    assert row["deviation_tenths_c"] == -20  # latest reading
    # A range covering only the in-band reading is ok.
    sliced = cooling.cooling_deviation_report(store, from_date="2027-03-02", to_date="2027-03-02")
    assert sliced["ok"] is True
    assert sliced["out_of_band_readings"] == 0
    rows, total = cooling.list_cooling_readings(store, cooling_system_code="hvac-1")
    assert total == 4 and rows[0]["temperature_c"] == "16"


def make_link(store: Store, code: str = "link-1", **overrides: object) -> dict:
    values: dict[str, object] = {
        "actor": ACTOR,
        "code": code,
        "site_code": "cerro-alto",
        "provider": "AndesNet",
        "bandwidth_mbps": 1000,
    }
    values.update(overrides)
    return network.create_network_link(store, **values)  # type: ignore[arg-type]


def link_check(
    store: Store, at: str, ok: bool, throughput: int = 900, code: str = "link-1"
) -> dict:
    return network.record_link_check(
        store,
        actor=ACTOR,
        network_link_code=code,
        checked_at=at,
        ok=ok,
        latency_milli_ms=12_000,
        packet_loss_bps=0 if ok else 10_000,
        throughput_mbps=throughput if ok else 0,
    )


def test_network_sla_hand_computed(store: Store) -> None:
    seed_site(store)
    make_link(store)
    make_link(store, "link-2", provider="BackupCo", bandwidth_mbps=100)
    link_check(store, "2027-03-01T20:00:00Z", True)
    link_check(store, "2027-03-01T20:10:00Z", True)
    failed = link_check(store, "2027-03-01T20:20:00Z", False)
    assert failed["ok"] is False
    with raises_code(ConflictError, "link_check_exists"):
        link_check(store, "2027-03-01T20:20:00Z", True)
    report = network.network_sla_report(store)
    assert report["ok"] is False
    # link-1: floor(2*10000/3) = 6666 bps, below the 9900 default;
    # link-2: no checks, null availability, also failing.
    assert report["below_target_links"] == ["link-1", "link-2"]
    rows = {row["network_link_code"]: row for row in report["records"]}  # type: ignore[union-attr]
    assert rows["link-1"]["availability_bps"] == 6666
    assert rows["link-1"]["checks"] == 3
    assert rows["link-1"]["ok_checks"] == 2
    assert rows["link-1"]["mean_latency_milli_ms"] == 12_000
    assert rows["link-1"]["max_packet_loss_bps"] == 10_000
    assert rows["link-2"]["availability_bps"] is None
    lowered = network.network_sla_report(store, site_code="cerro-alto", target_bps=6666)
    assert lowered["below_target_links"] == ["link-2"]
    listed, total = network.list_network_links(store, site_code="cerro-alto")
    assert total == 2
    checks, total = network.list_link_checks(store, network_link_code="link-1")
    assert total == 3 and checks[0]["ok"] is False
    network.set_network_link_status(store, actor=ACTOR, code="link-2", status="decommissioned")
    with raises_code(StateError, "network_link_decommissioned"):
        link_check(store, NIGHT, True, code="link-2")


def make_product(store: Store, code: str, size_bytes: int) -> dict:
    return products.create_product(
        store,
        actor=ACTOR,
        code=code,
        product_type="raw",
        pipeline_name="ingest",
        pipeline_version="1",
        file_path=f"data/{code}.fits",
        size_bytes=size_bytes,
        checksum_sha256="a" * 64,
        run_code="run-1",
    )


def test_transfer_estimates_exact(run_with_target: Store) -> None:
    store = run_with_target
    make_link(store)
    # Stated throughput: 900 MB at 1000 Mbps * 90% efficiency is
    # 7.2e9 bits / 9e8 bps = exactly 8 seconds.
    estimate = network_transfer.transfer_estimate(
        store, network_link_code="link-1", size_bytes=900_000_000, throughput_mbps=1000
    )
    assert estimate["estimated_seconds"] == 8
    assert estimate["throughput_source"] == "stated"
    # Ceiling: one byte still takes a whole second at 1 Mbps.
    tiny = network_transfer.transfer_estimate(
        store,
        network_link_code="link-1",
        size_bytes=1,
        throughput_mbps=1,
        efficiency_bps=10_000,
    )
    assert tiny["estimated_seconds"] == 1
    zero = network_transfer.transfer_estimate(
        store, network_link_code="link-1", size_bytes=0, throughput_mbps=1
    )
    assert zero["estimated_seconds"] == 0
    # No stated throughput and no checks: nominal bandwidth.
    fallback = network_transfer.transfer_estimate(
        store, network_link_code="link-1", size_bytes=900_000_000
    )
    assert fallback["throughput_source"] == "bandwidth"
    assert fallback["estimated_seconds"] == 8
    # Latest ok check wins over bandwidth.
    link_check(store, NIGHT, True, throughput=500)
    measured = network_transfer.transfer_estimate(
        store, network_link_code="link-1", size_bytes=900_000_000
    )
    assert measured["throughput_source"] == "latest_ok_check"
    assert measured["throughput_mbps"] == 500
    assert measured["estimated_seconds"] == 16  # 7.2e9 / (500e6 * 0.9)
    with raises_code(ValidationError, "transfer_size_required", exit_code=2):
        network_transfer.transfer_estimate(store, network_link_code="link-1")
    with raises_code(ConflictError, "network_throughput_zero"):
        network_transfer.transfer_estimate(
            store, network_link_code="link-1", size_bytes=10, throughput_mbps=0
        )
    # Product sizes and the sequential queue plan.
    make_product(store, "raw-1", 450_000_000)
    make_product(store, "raw-2", 900_000_000)
    by_product = network_transfer.transfer_estimate(
        store, network_link_code="link-1", product_code="raw-1", throughput_mbps=1000
    )
    assert by_product["estimated_seconds"] == 4
    plan = network_transfer.transfer_queue_plan(
        store,
        network_link_code="link-1",
        product_codes=("raw-1", "raw-2"),
        throughput_mbps=1000,
    )
    assert plan["total_bytes"] == 1_350_000_000
    assert plan["total_estimated_seconds"] == 12
    assert [item["cumulative_seconds"] for item in plan["items"]] == [4, 12]  # type: ignore[union-attr]
    with raises_code(ValidationError, "transfer_queue_duplicate"):
        network_transfer.transfer_queue_plan(
            store, network_link_code="link-1", product_codes=("raw-1", "raw-1")
        )
    with raises_code(ValidationError, "transfer_queue_empty"):
        network_transfer.transfer_queue_plan(store, network_link_code="link-1", product_codes=())
    withdraw_product(store, actor=ACTOR, code="raw-2", reason="corrupt")
    with raises_code(ConflictError, "product_withdrawn"):
        network_transfer.transfer_queue_plan(
            store, network_link_code="link-1", product_codes=("raw-2",)
        )


def seed_ready_site(store: Store) -> None:
    """A site that passes every readiness component at 20:10."""
    seed_site(store)
    make_enclosure(store)
    make_reading(store)  # safe at 20:00
    event(store, "close", "2027-03-01T19:00:00Z")
    make_power(store)
    power_reading(store, NIGHT, 2000)
    make_cooling(store)
    cooling_reading(store, NIGHT, "18.5")
    make_link(store)
    link_check(store, NIGHT, True)


def test_facility_readiness_ready_and_reasons(store: Store) -> None:
    seed_ready_site(store)
    report = facility.facility_readiness(store, site_code="cerro-alto", at="2027-03-01T20:10:00Z")
    assert report["ready"] is True
    assert report["reasons"] == []
    assert report["power"]["headroom_watts"] == 1000  # type: ignore[index]
    assert report["conditions"]["status"] == "safe"  # type: ignore[index]
    # Overload the power system: readiness fails naming the system.
    power_reading(store, "2027-03-01T20:05:00Z", 3300)
    report = facility.facility_readiness(store, site_code="cerro-alto", at="2027-03-01T20:10:00Z")
    assert report["ready"] is False
    assert report["reasons"] == ["power_overloaded:grid-1"]
    # Cooling out of band and an ongoing outage add their own reasons.
    cooling_reading(store, "2027-03-01T20:06:00Z", "21.0")
    from astrovault import outages

    outages.create_outage(
        store,
        actor=ACTOR,
        code="out-1",
        site_code="cerro-alto",
        started_at="2027-03-01T20:07:00Z",
        cause="grid-failure",
    )
    report = facility.facility_readiness(store, site_code="cerro-alto", at="2027-03-01T20:10:00Z")
    assert "cooling_out_of_band:hvac-1" in report["reasons"]  # type: ignore[operator]
    assert "outage_ongoing" in report["reasons"]  # type: ignore[operator]
    whole = facility.facility_report(store, at="2027-03-01T20:10:00Z")
    assert whole["ok"] is False
    assert whole["unready_sites"] == ["cerro-alto"]
    counts = metrics(store)["facilities"]  # type: ignore[index]
    assert counts["overloaded_power_systems"] == 1
    assert counts["cooling_out_of_band"] == 1
    assert counts["ongoing_outages"] == 1
    assert counts["operational_enclosures"] == 1


def test_facility_readiness_empty_site(store: Store) -> None:
    make_site(store)
    report = facility.facility_readiness(store, site_code="cerro-alto", at="2027-03-01T20:10:00Z")
    assert report["ready"] is False
    assert "no_enclosure" in report["reasons"]  # type: ignore[operator]
    assert "no_operational_power" in report["reasons"]  # type: ignore[operator]
    assert "conditions_unknown" in report["reasons"]  # type: ignore[operator]
    assert "cooling_not_configured" in report["warnings"]  # type: ignore[operator]
    assert "network_not_configured" in report["warnings"]  # type: ignore[operator]
    # A second, empty site makes the whole-network report partial too.
    make_site(store, "other-site")
    whole = facility.facility_report(store, at="2027-03-01T20:10:00Z")
    assert whole["sites"] == 2
    assert whole["ready_sites"] == 0
