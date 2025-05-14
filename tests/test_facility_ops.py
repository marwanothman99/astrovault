"""Facilities: cooling deviation, network SLA/transfer, readiness.

Hand-computed expectations: out-of-band minutes follow the documented
sampling-interval estimate, SLA availability is floored basis points
(2 of 3 checks is 6666), and transfer seconds are exact ceilings.
"""

from astrovault import (
    cooling,
    enclosures,
    facility,
    network,
    network_transfer,
    outages,
    power,
    products,
)
from astrovault.archive import withdraw_product
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.metrics import metrics
from astrovault.registry_common import Page
from astrovault.store import Store
from tests.conftest import (
    ACTOR,
    call_with,
    make_reading,
    make_site,
    raises_code,
)
from tests.test_facilities import event, make_enclosure, make_power, power_reading

NIGHT = "2027-03-01T20:00:00Z"


def make_cooling(store: Store, code: str = "hvac-1", **overrides: object) -> dict:
    defaults = {
        "code": "hvac-1",
        "site_code": "cerro-alto",
        "kind": "hvac",
        "setpoint_c": "18.0",
        "tolerance_c": "1.0",
    }
    return call_with(store, cooling.create_cooling_system, defaults, {"code": code, **overrides})


def cooling_reading(store: Store, at: str, temperature: str, code: str = "hvac-1") -> dict:
    return cooling.record_cooling_reading(
        store,
        actor=ACTOR,
        cooling_system_code=code,
        recorded_at=at,
        temperature_c=temperature,
    )


def test_cooling_scope_and_setpoint_exactness(site_store: Store) -> None:
    with raises_code(ValidationError, "cooling_scope_required", exit_code=2):
        make_cooling(site_store, site_code=None)
    with raises_code(ValidationError, "cooling_scope_required"):
        make_cooling(site_store, instrument_code="cam-1")
    with raises_code(ValidationError, "fractional_tenths"):
        make_cooling(site_store, setpoint_c="18.05")
    created = make_cooling(site_store)
    assert created["setpoint_tenths_c"] == 180
    assert created["setpoint_c"] == "18"
    assert created["tolerance_tenths_c"] == 10
    cryo = make_cooling(
        site_store,
        "cryo-1",
        site_code=None,
        instrument_code="cam-1",
        kind="cryocooler",
        setpoint_c="-110.5",
        tolerance_c=None,
    )
    assert cryo["setpoint_tenths_c"] == -1105
    assert cryo["tolerance_tenths_c"] == 10  # declared default
    listed, total = cooling.list_cooling_systems(site_store, instrument_code="cam-1")
    assert total == 1 and listed[0]["code"] == "cryo-1"
    # Exactly at tolerance is in band; one tenth beyond is out.
    at_limit = cooling_reading(site_store, NIGHT, "19.0")
    assert at_limit["deviation_tenths_c"] == 10
    assert at_limit["out_of_band"] is False
    beyond = cooling_reading(site_store, "2027-03-01T20:10:00Z", "19.1")
    assert beyond["out_of_band"] is True
    with raises_code(ConflictError, "cooling_reading_exists"):
        cooling_reading(site_store, NIGHT, "18.0")
    cooling.set_cooling_system_status(
        site_store, actor=ACTOR, code="hvac-1", status="decommissioned"
    )
    with raises_code(StateError, "cooling_system_decommissioned"):
        cooling_reading(site_store, "2027-03-01T21:00:00Z", "18.0")


def test_cooling_deviation_report_hand_computed(site_store: Store) -> None:
    make_cooling(site_store)
    # Deviations: +20 (out), +20 (out), 0 (in), -20 (out, last in range).
    cooling_reading(site_store, "2027-03-01T20:00:00Z", "20.0")
    cooling_reading(site_store, "2027-03-01T20:10:00Z", "20.0")
    cooling_reading(site_store, "2027-03-01T20:30:00Z", "18.0")
    cooling_reading(site_store, "2027-03-01T20:40:00Z", "16.0")
    report = cooling.cooling_deviation_report(site_store, cooling_system_code="hvac-1")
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
    sliced = cooling.cooling_deviation_report(
        site_store, from_date="2027-03-02", to_date="2027-03-02"
    )
    assert sliced["ok"] is True
    assert sliced["out_of_band_readings"] == 0
    rows, total = cooling.list_cooling_readings(site_store, cooling_system_code="hvac-1")
    assert total == 4 and rows[0]["temperature_c"] == "16"


def make_link(site_store: Store, code: str = "link-1", **overrides: object) -> dict:
    defaults = {
        "code": "link-1",
        "site_code": "cerro-alto",
        "provider": "AndesNet",
        "bandwidth_mbps": 1000,
    }
    return call_with(site_store, network.create_network_link, defaults, {"code": code, **overrides})


def link_check(
    site_store: Store, at: str, ok: bool, throughput: int = 900, code: str = "link-1"
) -> dict:
    return network.record_link_check(
        site_store,
        actor=ACTOR,
        network_link_code=code,
        checked_at=at,
        ok=ok,
        latency_milli_ms=12_000,
        packet_loss_bps=0 if ok else 10_000,
        throughput_mbps=throughput if ok else 0,
    )


def test_network_sla_hand_computed(site_store: Store) -> None:
    make_link(site_store)
    make_link(site_store, "link-2", provider="BackupCo", bandwidth_mbps=100)
    link_check(site_store, "2027-03-01T20:00:00Z", True)
    link_check(site_store, "2027-03-01T20:10:00Z", True)
    failed = link_check(site_store, "2027-03-01T20:20:00Z", False)
    assert failed["ok"] is False
    with raises_code(ConflictError, "link_check_exists"):
        link_check(site_store, "2027-03-01T20:20:00Z", True)
    report = network.network_sla_report(site_store)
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
    lowered = network.network_sla_report(site_store, site_code="cerro-alto", target_bps=6666)
    assert lowered["below_target_links"] == ["link-2"]
    listed, total = network.list_network_links(site_store, site_code="cerro-alto")
    assert total == 2
    checks, total = network.list_link_checks(site_store, network_link_code="link-1")
    assert total == 3 and checks[0]["ok"] is False
    network.set_network_link_status(site_store, actor=ACTOR, code="link-2", status="decommissioned")
    with raises_code(StateError, "network_link_decommissioned"):
        link_check(site_store, NIGHT, True, code="link-2")


def make_product(site_store: Store, code: str, size_bytes: int) -> dict:
    return products.create_product(
        site_store,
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
    site_store = run_with_target
    make_link(site_store)
    # Stated throughput: 900 MB at 1000 Mbps * 90% efficiency is
    # 7.2e9 bits / 9e8 bps = exactly 8 seconds.
    estimate = network_transfer.transfer_estimate(
        site_store, network_link_code="link-1", size_bytes=900_000_000, throughput_mbps=1000
    )
    assert estimate["estimated_seconds"] == 8
    assert estimate["throughput_source"] == "stated"
    # Ceiling: one byte still takes a whole second at 1 Mbps.
    tiny = network_transfer.transfer_estimate(
        site_store,
        network_link_code="link-1",
        size_bytes=1,
        throughput_mbps=1,
        efficiency_bps=10_000,
    )
    assert tiny["estimated_seconds"] == 1
    zero = network_transfer.transfer_estimate(
        site_store, network_link_code="link-1", size_bytes=0, throughput_mbps=1
    )
    assert zero["estimated_seconds"] == 0
    # No stated throughput and no checks: nominal bandwidth.
    fallback = network_transfer.transfer_estimate(
        site_store, network_link_code="link-1", size_bytes=900_000_000
    )
    assert fallback["throughput_source"] == "bandwidth"
    assert fallback["estimated_seconds"] == 8
    # Latest ok check wins over bandwidth.
    link_check(site_store, NIGHT, True, throughput=500)
    measured = network_transfer.transfer_estimate(
        site_store, network_link_code="link-1", size_bytes=900_000_000
    )
    assert measured["throughput_source"] == "latest_ok_check"
    assert measured["throughput_mbps"] == 500
    assert measured["estimated_seconds"] == 16  # 7.2e9 / (500e6 * 0.9)
    with raises_code(ValidationError, "transfer_size_required", exit_code=2):
        network_transfer.transfer_estimate(site_store, network_link_code="link-1")
    with raises_code(ConflictError, "network_throughput_zero"):
        network_transfer.transfer_estimate(
            site_store, network_link_code="link-1", size_bytes=10, throughput_mbps=0
        )
    # Product sizes and the sequential queue plan.
    make_product(site_store, "raw-1", 450_000_000)
    make_product(site_store, "raw-2", 900_000_000)
    by_product = network_transfer.transfer_estimate(
        site_store, network_link_code="link-1", product_code="raw-1", throughput_mbps=1000
    )
    assert by_product["estimated_seconds"] == 4
    plan = network_transfer.transfer_queue_plan(
        site_store,
        network_link_code="link-1",
        product_codes=("raw-1", "raw-2"),
        throughput_mbps=1000,
    )
    assert plan["total_bytes"] == 1_350_000_000
    assert plan["total_estimated_seconds"] == 12
    assert [item["cumulative_seconds"] for item in plan["items"]] == [4, 12]  # type: ignore[union-attr]
    with raises_code(ValidationError, "transfer_queue_duplicate"):
        network_transfer.transfer_queue_plan(
            site_store, network_link_code="link-1", product_codes=("raw-1", "raw-1")
        )
    with raises_code(ValidationError, "transfer_queue_empty"):
        network_transfer.transfer_queue_plan(
            site_store, network_link_code="link-1", product_codes=()
        )
    withdraw_product(site_store, actor=ACTOR, code="raw-2", reason="corrupt")
    with raises_code(ConflictError, "product_withdrawn"):
        network_transfer.transfer_queue_plan(
            site_store, network_link_code="link-1", product_codes=("raw-2",)
        )


def seed_ready_site(site_store: Store) -> None:
    """A site that passes every readiness component at 20:10."""
    make_enclosure(site_store)
    make_reading(site_store)  # safe at 20:00
    event(site_store, "close", "2027-03-01T19:00:00Z")
    make_power(site_store)
    power_reading(site_store, NIGHT, 2000)
    make_cooling(site_store)
    cooling_reading(site_store, NIGHT, "18.5")
    make_link(site_store)
    link_check(site_store, NIGHT, True)


def test_facility_readiness_ready_and_reasons(site_store: Store) -> None:
    seed_ready_site(site_store)
    report = facility.facility_readiness(
        site_store, site_code="cerro-alto", at="2027-03-01T20:10:00Z"
    )
    assert report["ready"] is True
    assert report["reasons"] == []
    assert report["power"]["headroom_watts"] == 1000  # type: ignore[index]
    assert report["conditions"]["status"] == "safe"  # type: ignore[index]
    # Overload the power system: readiness fails naming the system.
    power_reading(site_store, "2027-03-01T20:05:00Z", 3300)
    report = facility.facility_readiness(
        site_store, site_code="cerro-alto", at="2027-03-01T20:10:00Z"
    )
    assert report["ready"] is False
    assert report["reasons"] == ["power_overloaded:grid-1"]
    # Cooling out of band and an ongoing outage add their own reasons.
    cooling_reading(site_store, "2027-03-01T20:06:00Z", "21.0")
    from astrovault import outages

    outages.create_outage(
        site_store,
        actor=ACTOR,
        code="out-1",
        site_code="cerro-alto",
        started_at="2027-03-01T20:07:00Z",
        cause="grid-failure",
    )
    report = facility.facility_readiness(
        site_store, site_code="cerro-alto", at="2027-03-01T20:10:00Z"
    )
    assert "cooling_out_of_band:hvac-1" in report["reasons"]  # type: ignore[operator]
    assert "outage_ongoing" in report["reasons"]  # type: ignore[operator]
    whole = facility.facility_report(site_store, at="2027-03-01T20:10:00Z")
    assert whole["ok"] is False
    assert whole["unready_sites"] == ["cerro-alto"]
    counts = metrics(site_store)["facilities"]  # type: ignore[index]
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


def test_facility_readiness_reason_matrix(site_store: Store) -> None:
    """Each subsystem's fault/maintenance/missing states name themselves."""
    from astrovault import enclosures, instruments, interlocks, power, sites
    from astrovault.safety_common import AssetScope

    seed_ready_site(site_store)
    at = "2027-03-01T20:10:00Z"

    def reasons() -> list[str]:
        report = facility.facility_readiness(site_store, site_code="cerro-alto", at=at)
        return list(report["reasons"])  # type: ignore[arg-type]

    def warnings() -> list[str]:
        report = facility.facility_readiness(site_store, site_code="cerro-alto", at=at)
        return list(report["warnings"])  # type: ignore[arg-type]

    # A redundant generator in maintenance warns; in fault it blocks.
    make_power(site_store, "gen-1", kind="generator", capacity_watts=2000)
    power.set_power_system_status(site_store, actor=ACTOR, code="gen-1", status="maintenance")
    assert warnings() == ["power_maintenance:gen-1"]
    assert reasons() == []
    power.set_power_system_status(site_store, actor=ACTOR, code="gen-1", status="fault")
    assert reasons() == ["power_fault:gen-1"]
    power.set_power_system_status(site_store, actor=ACTOR, code="gen-1", status="decommissioned")
    assert reasons() == []
    # An operational system with no reading cannot prove headroom.
    make_power(site_store, "solar-1", kind="solar", capacity_watts=500)
    assert reasons() == ["power_reading_missing:solar-1"]
    power.set_power_system_status(site_store, actor=ACTOR, code="solar-1", status="decommissioned")
    # Cooling: maintenance warns, fault blocks, missing reading blocks.
    cooling.set_cooling_system_status(site_store, actor=ACTOR, code="hvac-1", status="maintenance")
    assert warnings() == ["cooling_maintenance:hvac-1"]
    cooling.set_cooling_system_status(site_store, actor=ACTOR, code="hvac-1", status="fault")
    assert reasons() == ["cooling_fault:hvac-1"]
    cooling.set_cooling_system_status(site_store, actor=ACTOR, code="hvac-1", status="operational")
    make_cooling(site_store, "chiller-1", kind="chiller", setpoint_c="10.0")
    assert reasons() == ["cooling_reading_missing:chiller-1"]
    cooling.set_cooling_system_status(
        site_store, actor=ACTOR, code="chiller-1", status="decommissioned"
    )
    # Instrument-scoped cooling counts once the instrument is mounted.
    instruments.mount_instrument(site_store, actor=ACTOR, code="cam-1", telescope_code="tel-1")
    make_cooling(
        site_store,
        "cryo-1",
        site_code=None,
        instrument_code="cam-1",
        kind="cryocooler",
        setpoint_c="-110.0",
    )
    assert reasons() == ["cooling_reading_missing:cryo-1"]
    cooling_reading(site_store, "2027-03-01T20:05:00Z", "-109.5", code="cryo-1")
    assert reasons() == []
    # Network: maintenance warns, fault blocks, unchecked and below-SLA block.
    network.set_network_link_status(site_store, actor=ACTOR, code="link-1", status="maintenance")
    assert warnings() == ["network_maintenance:link-1"]
    network.set_network_link_status(site_store, actor=ACTOR, code="link-1", status="fault")
    assert reasons() == ["network_fault:link-1"]
    network.set_network_link_status(site_store, actor=ACTOR, code="link-1", status="operational")
    make_link(site_store, "link-2", provider="BackupCo", bandwidth_mbps=100)
    assert reasons() == ["network_no_checks:link-2"]
    link_check(site_store, "2027-03-01T20:05:00Z", False, code="link-2")
    assert reasons() == ["network_below_sla:link-2"]
    network.set_network_link_status(site_store, actor=ACTOR, code="link-2", status="decommissioned")
    assert reasons() == []
    # Enclosure states: maintenance and fault block, decommissioned warns
    # only while another enclosure keeps the site covered.
    make_enclosure(site_store, "dome-2", telescope_code=None)
    assert reasons() == ["enclosure_state_unknown:dome-2"]
    event(site_store, "close", "2027-03-01T20:06:00Z", code="dome-2")
    enclosures.set_enclosure_status(site_store, actor=ACTOR, code="dome-2", status="maintenance")
    assert reasons() == ["enclosure_not_operational:dome-2"]
    enclosures.set_enclosure_status(site_store, actor=ACTOR, code="dome-2", status="fault")
    assert reasons() == ["enclosure_fault:dome-2"]
    enclosures.set_enclosure_status(site_store, actor=ACTOR, code="dome-2", status="decommissioned")
    assert warnings() == ["enclosure_decommissioned:dome-2"]
    assert reasons() == []
    # An instrument-scoped interlock blocks readiness too.
    interlocks.engage_interlock(
        site_store,
        actor="safety-lead",
        code="hold-cam",
        scope=AssetScope("instrument", "cam-1"),
        interlock_type="cooling",
        reason="cryocooler service",
    )
    assert reasons() == ["interlock_engaged:hold-cam"]
    interlocks.release_interlock(site_store, actor=ACTOR, code="hold-cam", reason="serviced")
    # Site status itself is a reason when not active.
    sites.set_site_status(site_store, actor=ACTOR, code="cerro-alto", status="maintenance")
    assert reasons() == ["site_not_active:maintenance"]


def test_link_check_ok_flag_must_be_boolean(site_store: Store) -> None:
    make_link(site_store)
    with raises_code(ValidationError, "invalid_flag", exit_code=2):
        network.record_link_check(
            site_store,
            actor=ACTOR,
            network_link_code="link-1",
            checked_at=NIGHT,
            ok="yes",  # type: ignore[arg-type]
            latency_milli_ms=1000,
            packet_loss_bps=0,
            throughput_mbps=100,
        )


def test_facility_catalogue_filters_and_terminal_status(site_store: Store) -> None:
    """Catalogue filters/search and decommissioned-terminal lifecycle."""
    make_enclosure(site_store)
    make_enclosure(site_store, "roll-1", kind="roll-off", telescope_code=None)
    make_power(site_store)
    make_power(site_store, "gen-1", kind="generator", capacity_watts=1500)
    make_cooling(site_store)
    make_cooling(site_store, "chiller-1", kind="chiller", setpoint_c="10.0")
    make_link(site_store)
    make_link(site_store, "link-2", provider="BackupCo", bandwidth_mbps=100)

    rows, total = enclosures.list_enclosures(site_store, kind="roll-off")
    assert total == 1 and rows[0]["code"] == "roll-1"
    rows, total = enclosures.list_enclosures(site_store, telescope_code="tel-1")
    assert total == 1 and rows[0]["shutter_state"] == "unknown"
    rows, total = enclosures.list_enclosures(
        site_store, page=Page(status="operational", search="roll")
    )
    assert total == 1 and rows[0]["kind"] == "roll-off"
    rows, total = power.list_power_systems(
        site_store, site_code="cerro-alto", kind="generator", page=Page(search="gen")
    )
    assert total == 1 and rows[0]["capacity_watts"] == 1500
    rows, total = cooling.list_cooling_systems(
        site_store, site_code="cerro-alto", kind="chiller", page=Page(search="chiller")
    )
    assert total == 1 and rows[0]["setpoint_c"] == "10"
    rows, total = network.list_network_links(
        site_store, site_code="cerro-alto", page=Page(status="operational", search="Backup")
    )
    assert total == 1 and rows[0]["provider"] == "BackupCo"

    # Every facility lifecycle ends at decommissioned; no resurrection.
    setters = (
        (enclosures.set_enclosure_status, "roll-1"),
        (power.set_power_system_status, "gen-1"),
        (cooling.set_cooling_system_status, "chiller-1"),
        (network.set_network_link_status, "link-2"),
    )
    for setter, code in setters:
        changed = setter(site_store, actor=ACTOR, code=code, status="decommissioned")
        assert changed["status"] == "decommissioned"
        with raises_code(StateError, "invalid_transition", exit_code=1):
            setter(site_store, actor=ACTOR, code=code, status="operational")
    rows, total = network.list_network_links(site_store, page=Page(status="decommissioned"))
    assert total == 1 and rows[0]["code"] == "link-2"
    with raises_code(ValidationError, "unknown_filter", exit_code=2):
        power.list_power_systems(site_store, provider="AndesNet")  # type: ignore[call-arg]


def test_facility_report_scopes_bounds_and_child_parents(site_store: Store) -> None:
    """Report scopes must exist; paging and bps bounds are exact."""
    make_power(site_store)
    make_cooling(site_store)
    make_link(site_store)
    power_reading(site_store, NIGHT, 1200)
    cooling_reading(site_store, NIGHT, "18.2")
    link_check(site_store, NIGHT, True)

    with raises_code(NotFoundError, "site_not_found", exit_code=1):
        power.power_load_report(site_store, site_code="nowhere")
    with raises_code(NotFoundError, "cooling_system_not_found", exit_code=1):
        cooling.cooling_deviation_report(site_store, cooling_system_code="nowhere")
    with raises_code(NotFoundError, "site_not_found", exit_code=1):
        network.network_sla_report(site_store, site_code="nowhere")
    with raises_code(ValidationError, "out_of_range", exit_code=2):
        power.power_load_report(site_store, limit=0)
    with raises_code(ValidationError, "out_of_range", exit_code=2):
        cooling.cooling_deviation_report(site_store, offset=-1)
    with raises_code(ValidationError, "out_of_range", exit_code=2):
        network.network_sla_report(site_store, target_bps=10_001)
    with raises_code(ValidationError, "out_of_range", exit_code=2):
        facility.facility_readiness(site_store, site_code="cerro-alto", sla_target_bps=-1)
    with raises_code(NotFoundError, "power_system_not_found", exit_code=1):
        power.list_power_readings(site_store, power_system_code="nowhere")
    with raises_code(NotFoundError, "cooling_system_not_found", exit_code=1):
        cooling.list_cooling_readings(site_store, cooling_system_code="nowhere")
    with raises_code(NotFoundError, "network_link_not_found", exit_code=1):
        network.list_link_checks(site_store, network_link_code="nowhere")

    # Offset beyond the only row is an empty page, not an error, and
    # the headline totals still describe the whole scoped report.
    load = power.power_load_report(site_store, site_code="cerro-alto", limit=1, offset=5)
    deviation = cooling.cooling_deviation_report(site_store, limit=1, offset=5)
    sla = network.network_sla_report(site_store, limit=1, offset=5)
    assert [report["records"] for report in (load, deviation, sla)] == [[], [], []]
    assert load["total"] == load["total_load_watts"] // 1200 == 1
    assert deviation["systems"] == sla["links"] == 1


def test_outage_catalogue_filters_and_search(site_store: Store) -> None:
    """Outages filter by site, cause, lifecycle status, and search."""
    make_power(site_store)
    outages.create_outage(
        site_store,
        actor=ACTOR,
        code="out-grid",
        site_code="cerro-alto",
        started_at="2027-03-01T21:00:00Z",
        ended_at="2027-03-01T21:30:00Z",
        cause="grid-failure",
        power_system_codes=("grid-1",),
    )
    outages.create_outage(
        site_store,
        actor=ACTOR,
        code="out-weather",
        site_code="cerro-alto",
        started_at="2027-03-01T22:00:00Z",
        cause="weather",
    )
    rows, total = outages.list_outages(site_store, cause="weather")
    assert total == 1 and rows[0]["status"] == "ongoing"
    rows, total = outages.list_outages(site_store, Page(status="ended", search="grid"))
    assert total == 1 and rows[0]["duration_minutes"] == 30
    assert rows[0]["affected_power_systems"] == ["grid-1"]
    rows, total = outages.list_outages(site_store, site_code="cerro-alto", cause="unknown")
    assert total == 0 and rows == []
    with raises_code(ValidationError, "unknown_filter", exit_code=2):
        outages.list_outages(site_store, provider="AndesNet")
