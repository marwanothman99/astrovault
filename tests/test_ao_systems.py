"""AO systems and performance rows: declaration, exact units, aggregates.

The seed network is site cerro-alto, telescope tel-1 with imager
cam-1 mounted, and AO system ao-1 (1000 actuators, Shack-Hartmann,
500 Hz). Aggregate expectations are hand-computed: Strehl rows of
6000, 7001, and 5000 bps mean 6000.33, rounding to 6000; two closed
loops of three floor to 6666 bps, never 6667.

The seed mounts its instrument before declaring the AO system,
because the domain refuses an instrument link that is not a current
mount; tests that want the refusal build their own unmounted
instrument rather than weakening the seed. Expected aggregates are
computed from the stated rows by hand in each test, including the
half-open window boundary, so a change to window semantics fails
here rather than passing by construction.

Aggregate rounding tests choose half-way cases deliberately, so
the half-even rule is pinned by evidence rather than assumed from
the implementation's current behaviour.
"""

from __future__ import annotations

from astrovault import ao_performance, ao_systems, instruments
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, factory, make_instrument, make_site, make_telescope, raises_code

make_ao_system = factory(
    ao_systems.create_ao_system,
    {
        "code": "ao-1",
        "telescope_code": "tel-1",
        "name": "AO One",
        "actuators": 1000,
        "wfs_kind": "shack-hartmann",
        "loop_rate_hz": 500,
    },
)

make_performance = factory(
    ao_performance.record_performance,
    {
        "ao_system_code": "ao-1",
        "recorded_at": "2027-03-01T21:00:00Z",
        "strehl_percent": "60",
        "residual_rms_nm": 150,
        "seeing_arcsec": "0.8",
        "guide_star_magnitude": "12.5",
        "loop_closed": True,
        "wavelength_nm": 1650,
    },
)


def seed_ao(store: Store) -> dict:
    """Site, telescope, mounted imager, and AO system ao-1."""
    make_site(store)
    make_telescope(store)
    make_instrument(store)
    instruments.mount_instrument(store, actor=ACTOR, code="cam-1", telescope_code="tel-1")
    return make_ao_system(store, instrument_code="cam-1")


def test_create_ao_system_and_summary(store: Store) -> None:
    row = seed_ao(store)
    assert row["status"] == "operational" and row["instrument_code"] == "cam-1"
    assert row["actuators"] == 1000 and row["loop_rate_hz"] == 500
    summary = ao_systems.ao_system_summary(store, "ao-1")
    assert summary["site_code"] == "cerro-alto"
    assert summary["sessions"] == 0 and summary["propagation_minutes"] == 0
    performance = summary["performance"]
    assert isinstance(performance, dict)
    assert performance["performance_rows"] == 0 and performance["mean_strehl_bps"] is None


def test_create_ao_system_refusals(store: Store) -> None:
    seed_ao(store)
    with raises_code(NotFoundError, "telescope_not_found", 1):
        make_ao_system(store, "ao-2", telescope_code="ghost")
    with raises_code(ValidationError, "invalid_choice", 2):
        make_ao_system(store, "ao-2", wfs_kind="lenslet")
    with raises_code(ValidationError, "out_of_range", 2):
        make_ao_system(store, "ao-2", actuators=0)
    with raises_code(ValidationError, "out_of_range", 2):
        make_ao_system(store, "ao-2", loop_rate_hz=20_001)
    with raises_code(ConflictError, "ao_system_exists", 1):
        make_ao_system(store)
    make_telescope(store, "tel-2")
    make_instrument(store, "cam-2")
    instruments.mount_instrument(store, actor=ACTOR, code="cam-2", telescope_code="tel-2")
    with raises_code(ConflictError, "instrument_not_mounted", 1):
        make_ao_system(store, "ao-2", instrument_code="cam-2")


def test_ao_system_lifecycle_list_update(store: Store) -> None:
    seed_ao(store)
    make_ao_system(store, "ao-2", name="AO Two", wfs_kind="pyramid", instrument_code=None)
    ao_systems.set_ao_system_status(store, actor=ACTOR, code="ao-1", status="maintenance")
    ao_systems.set_ao_system_status(store, actor=ACTOR, code="ao-1", status="offline")
    with raises_code(StateError, "invalid_transition", 1):
        ao_systems.set_ao_system_status(store, actor=ACTOR, code="ao-1", status="operational")
    rows, total = ao_systems.list_ao_systems(store, wfs_kind="pyramid")
    assert total == 1 and rows[0]["code"] == "ao-2"
    rows, total = ao_systems.list_ao_systems(store, telescope_code="tel-1")
    assert total == 2
    row = ao_systems.update_ao_system(
        store, actor=ACTOR, code="ao-2", actuators=2000, loop_rate_hz=1000, notes="upgraded"
    )
    assert row["actuators"] == 2000 and row["notes"] == "upgraded"
    row = ao_systems.update_ao_system(
        store, actor=ACTOR, code="ao-1", clear_instrument=True, name="AO Uno"
    )
    assert row["instrument_code"] is None and row["name"] == "AO Uno"
    row = ao_systems.update_ao_system(store, actor=ACTOR, code="ao-1", instrument_code="cam-1")
    assert row["instrument_code"] == "cam-1"
    with raises_code(ValidationError, "ambiguous_quantity", 2):
        ao_systems.update_ao_system(
            store, actor=ACTOR, code="ao-1", instrument_code="cam-1", clear_instrument=True
        )
    with raises_code(ValidationError, "no_changes", 2):
        ao_systems.update_ao_system(store, actor=ACTOR, code="ao-1")
    with raises_code(NotFoundError, "ao_system_not_found", 1):
        ao_systems.update_ao_system(store, actor=ACTOR, code="ghost", name="Nope")


def test_record_performance_exact_units_and_prediction(store: Store) -> None:
    seed_ao(store)
    row = make_performance(store)
    assert row["strehl_bps"] == 6000 and row["strehl_percent"] == "60"
    assert row["seeing_milli_arcsec"] == 800 and row["seeing_arcsec"] == "0.8"
    assert row["guide_star_magnitude_milli"] == 12_500
    assert row["guide_star_magnitude"] == "12.5"
    assert row["loop_closed"] is True
    # Maréchal at 150 nm / 1650 nm predicts 7216 bps (model tests).
    assert row["predicted_strehl_bps"] == 7216
    assert row["strehl_delta_bps"] == 6000 - 7216
    assert row["marechal_reliable"] is True
    fetched = ao_performance.get_performance(store, int(row["id"]))
    assert fetched["recorded_at"] == "2027-03-01T21:00:00Z"
    bare = make_performance(
        store,
        recorded_at="2027-03-01T22:00:00Z",
        strehl_percent=None,
        strehl_bps=4500,
        wavelength_nm=None,
        loop_closed=False,
    )
    assert bare["predicted_strehl_bps"] is None and bare["loop_closed"] is False


def test_record_performance_refusals(store: Store) -> None:
    seed_ao(store)
    make_performance(store)
    with raises_code(ConflictError, "ao_performance_exists", 1):
        make_performance(store)
    with raises_code(NotFoundError, "ao_system_not_found", 1):
        make_performance(store, ao_system_code="ghost", recorded_at="2027-03-01T23:00:00Z")
    with raises_code(ValidationError, "out_of_range", 2):
        make_performance(store, recorded_at="2027-03-01T23:00:00Z", strehl_percent="100.01")
    with raises_code(ValidationError, "unknown_quantity_field", 2):
        make_performance(store, recorded_at="2027-03-01T23:00:00Z", coherence_ms=5)
    with raises_code(ValidationError, "invalid_flag", 2):
        make_performance(store, recorded_at="2027-03-01T23:00:00Z", loop_closed="yes")
    with raises_code(ValidationError, "datetime_not_minute_aligned", 2):
        make_performance(store, recorded_at="2027-03-01T23:00:30Z")
    with raises_code(NotFoundError, "ao_performance_not_found", 1):
        ao_performance.get_performance(store, 999)


def test_performance_aggregate_exact(store: Store) -> None:
    seed_ao(store)
    make_performance(store)
    make_performance(
        store,
        recorded_at="2027-03-01T22:00:00Z",
        strehl_percent=None,
        strehl_bps=7001,
        residual_rms_nm=120,
    )
    make_performance(
        store,
        recorded_at="2027-03-01T23:00:00Z",
        strehl_percent=None,
        strehl_bps=5000,
        residual_rms_nm=180,
        loop_closed=False,
    )
    aggregate = ao_performance.performance_aggregate(store, "ao-1")
    assert aggregate["performance_rows"] == 3
    assert aggregate["strehl_total_bps"] == 18_001
    assert aggregate["mean_strehl_bps"] == 6000
    assert aggregate["mean_residual_rms_nm"] == 150
    assert aggregate["loop_closed_rows"] == 2
    assert aggregate["loop_closure_bps"] == 6666
    assert aggregate["best_strehl_bps"] == 7001 and aggregate["worst_strehl_bps"] == 5000
    windowed = ao_performance.performance_aggregate(
        store, "ao-1", starts_at="2027-03-01T22:00:00Z", ends_at="2027-03-01T23:00:00Z"
    )
    assert windowed["performance_rows"] == 1 and windowed["mean_strehl_bps"] == 7001
    rows, total = ao_performance.list_performance(store, ao_system_code="ao-1")
    assert total == 3 and rows[0]["recorded_at"] == "2027-03-01T23:00:00Z"
    with raises_code(NotFoundError, "ao_system_not_found", 1):
        ao_performance.list_performance(store, ao_system_code="ghost")


def test_performance_aggregate_rounding_and_empty_window(store: Store) -> None:
    """Means round half-even; empty windows report nulls, not zeroes.

    Strehl rows of 6001 and 6002 bps mean 6001.5, which half-even
    rounds to 6002; rows of 6000 and 6001 mean 6000.5, rounding to
    6000. Residual means follow the same rule. A window containing
    no rows has no mean at all, and says so with nulls.
    """
    seed_ao(store)
    make_performance(store, strehl_percent=None, strehl_bps=6001, residual_rms_nm=101)
    make_performance(
        store,
        recorded_at="2027-03-01T22:00:00Z",
        strehl_percent=None,
        strehl_bps=6002,
        residual_rms_nm=102,
    )
    aggregate = ao_performance.performance_aggregate(store, "ao-1")
    assert aggregate["mean_strehl_bps"] == 6002
    assert aggregate["mean_residual_rms_nm"] == 102
    assert aggregate["loop_closure_bps"] == 10000
    empty = ao_performance.performance_aggregate(
        store, "ao-1", starts_at="2027-03-02T00:00:00Z", ends_at="2027-03-02T06:00:00Z"
    )
    assert empty["performance_rows"] == 0
    assert empty["mean_strehl_bps"] is None and empty["mean_residual_rms_nm"] is None
    assert empty["loop_closure_bps"] is None
    assert empty["best_strehl_bps"] is None and empty["worst_strehl_bps"] is None


def test_second_system_summary_is_independent(store: Store) -> None:
    """Summaries derive per system; a sibling system changes nothing."""
    seed_ao(store)
    make_ao_system(store, "ao-2", name="Ground Layer", wfs_kind="pyramid", actuators=241)
    make_performance(store)
    first = ao_systems.ao_system_summary(store, "ao-1")
    second = ao_systems.ao_system_summary(store, "ao-2")
    assert first["performance"]["performance_rows"] == 1
    assert second["performance"]["performance_rows"] == 0
    system = second["ao_system"]
    assert isinstance(system, dict)
    assert system["wfs_kind"] == "pyramid" and system["actuators"] == 241
    assert system["instrument_code"] is None
    assert second["laser_guide_stars"] == 0 and second["active_budgets"] == 0
    assert second["open_sessions"] == 0 and second["sessions"] == 0
