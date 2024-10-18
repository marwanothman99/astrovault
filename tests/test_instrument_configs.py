"""Instrument configs: versioning, activation atomicity, compatibility."""

from astrovault.config_activation import (
    activate_config,
    active_config,
    check_config_for_run,
    require_usable_config,
    retire_config,
)
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.instrument_configs import (
    create_config,
    get_config,
    list_configs,
    new_config_version,
    update_config,
)
from astrovault.instruments import create_instrument, set_instrument_status
from astrovault.registry_common import Page
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code


def make_config(store: Store, code: str = "cfg-1", **overrides: object) -> dict:
    kwargs: dict[str, object] = {
        "actor": ACTOR,
        "code": code,
        "instrument_code": "cam-1",
        "name": "deep-imaging",
        "kind": "imaging",
        "filter_name": "V",
        "readout_mode": "slow",
        "binning_x": 2,
        "binning_y": 2,
        "gain": "1.25",
        "default_exposure_seconds": 600,
    }
    kwargs.update(overrides)
    return create_config(store, **kwargs)  # type: ignore[arg-type]


def test_create_defaults_and_exact_gain(assets: Store) -> None:
    row = make_config(assets)
    assert row["status"] == "draft" and row["version"] == 1
    assert row["gain_milli"] == 1250 and row["gain"] == "1.25"
    assert row["binning"] == "2x2"
    minimal = make_config(
        assets,
        "cfg-min",
        name="survey",
        filter_name=None,
        gain=None,
        binning_x=1,
        binning_y=1,
        default_exposure_seconds=None,
    )
    assert minimal["gain_milli"] == 1000 and minimal["filter_name"] is None
    assert get_config(assets, "cfg-1")["name"] == "deep-imaging"
    rows, total = list_configs(assets, instrument_code="cam-1", kind="imaging")
    assert total == 2 and {r["code"] for r in rows} == {"cfg-1", "cfg-min"}
    rows, total = list_configs(assets, Page(search="deep"))
    assert total == 1


def test_create_validation(assets: Store) -> None:
    make_config(assets)
    with raises_code(ConflictError, "config_exists", 1):
        make_config(assets)
    with raises_code(NotFoundError, "instrument_not_found", 1):
        make_config(assets, "cfg-x", instrument_code="ghost-1")
    for overrides, code in (
        ({"kind": "radio"}, "invalid_choice"),
        ({"filter_name": "orange"}, "invalid_choice"),
        ({"readout_mode": "turbo"}, "invalid_choice"),
        ({"binning_x": 0}, "out_of_range"),
        ({"binning_y": 9}, "out_of_range"),
        ({"gain": "1.2345"}, "fractional_milli"),
        ({"gain": "0"}, "out_of_range"),
        ({"gain": "2", "gain_milli": 2000}, "ambiguous_quantity"),
        ({"default_exposure_seconds": 0}, "out_of_range"),
        ({"name": " "}, "blank_field"),
    ):
        with raises_code(ValidationError, code, 2):
            make_config(assets, "cfg-bad", **overrides)


def test_versions_increase_per_instrument_and_name(assets: Store) -> None:
    assert make_config(assets)["version"] == 1
    assert make_config(assets, "cfg-2")["version"] == 2
    # A different name or kind starts its own sequence.
    assert make_config(assets, "cfg-3", name="survey")["version"] == 1
    assert make_config(assets, "cfg-4", version=10)["version"] == 10
    with raises_code(ConflictError, "config_version_not_increasing", 1):
        make_config(assets, "cfg-5", version=10)
    with raises_code(ConflictError, "config_version_not_increasing", 1):
        make_config(assets, "cfg-5", version=3)
    cloned = new_config_version(assets, actor=ACTOR, code="cfg-4", new_code="cfg-6", binning_x=4)
    assert cloned["version"] == 11 and cloned["binning_x"] == 4
    assert cloned["status"] == "draft" and cloned["gain_milli"] == 1250


def test_update_draft_only(assets: Store) -> None:
    make_config(assets)
    updated = update_config(
        assets,
        actor=ACTOR,
        code="cfg-1",
        filter_name="",
        grating="",
        readout_mode="fast",
        binning_y=1,
        gain_milli=2000,
        default_exposure_seconds=300,
        notes="tuned",
    )
    assert updated["filter_name"] is None and updated["readout_mode"] == "fast"
    assert updated["gain"] == "2" and updated["notes"] == "tuned"
    with raises_code(ValidationError, "no_changes", 2):
        update_config(assets, actor=ACTOR, code="cfg-1")
    activate_config(assets, actor=ACTOR, code="cfg-1")
    with raises_code(StateError, "config_not_draft", 1):
        update_config(assets, actor=ACTOR, code="cfg-1", binning_x=1)


def test_activation_retires_incumbent_atomically(assets: Store) -> None:
    make_config(assets)
    make_config(assets, "cfg-2")
    make_config(
        assets, "cfg-spec", name="spec", kind="spectroscopy", filter_name=None, grating="R300"
    )
    first = activate_config(assets, actor=ACTOR, code="cfg-1")
    assert first["status"] == "active" and first["retired_config_code"] is None
    activate_config(assets, actor=ACTOR, code="cfg-spec")
    second = activate_config(assets, actor=ACTOR, code="cfg-2")
    assert second["retired_config_code"] == "cfg-1"
    assert get_config(assets, "cfg-1")["status"] == "retired"
    # The spectroscopy incumbent is a different kind: untouched.
    assert get_config(assets, "cfg-spec")["status"] == "active"
    assert active_config(assets, instrument_code="cam-1", kind="imaging")["code"] == "cfg-2"
    # Rollback: re-activating the retired config retires cfg-2.
    activate_config(assets, actor=ACTOR, code="cfg-1")
    assert get_config(assets, "cfg-2")["status"] == "retired"
    with raises_code(StateError, "already_in_state", 1):
        activate_config(assets, actor=ACTOR, code="cfg-1")
    retire_config(assets, actor=ACTOR, code="cfg-1")
    with raises_code(NotFoundError, "active_config_not_found", 1):
        active_config(assets, instrument_code="cam-1", kind="imaging")
    with raises_code(StateError, "already_in_state", 1):
        retire_config(assets, actor=ACTOR, code="cfg-1")


def test_retired_instrument_takes_no_configs(assets: Store) -> None:
    create_instrument(assets, actor=ACTOR, code="cam-2", name="Spare", kind="imager")
    set_instrument_status(assets, actor=ACTOR, code="cam-2", status="retired")
    with raises_code(StateError, "instrument_retired", 1):
        make_config(assets, "cfg-old", instrument_code="cam-2")


def test_require_usable_and_run_check(store: Store) -> None:
    from tests.test_runs import book, seed_network

    assets = store
    book(store, seed_network(store))  # run-1 on tel-1 with cam-1
    make_config(assets)
    with raises_code(StateError, "config_not_active", 1):
        require_usable_config(assets, "cfg-1", "cam-1")
    check = check_config_for_run(assets, code="cfg-1", run_code="run-1")
    assert check["compatible"] is False and check["reasons"] == ["config_not_active"]
    activate_config(assets, actor=ACTOR, code="cfg-1")
    assert require_usable_config(assets, "cfg-1", "cam-1")["code"] == "cfg-1"
    check = check_config_for_run(assets, code="cfg-1", run_code="run-1")
    assert check["compatible"] is True and check["reasons"] == []
    create_instrument(assets, actor=ACTOR, code="spec-1", name="Spec", kind="spectrograph")
    make_config(
        assets,
        "cfg-other",
        instrument_code="spec-1",
        name="spec",
        kind="spectroscopy",
        filter_name=None,
        grating="R300",
    )
    activate_config(assets, actor=ACTOR, code="cfg-other")
    with raises_code(ConflictError, "config_instrument_mismatch", 1):
        require_usable_config(assets, "cfg-other", "cam-1")
    check = check_config_for_run(assets, code="cfg-other", run_code="run-1")
    assert check["compatible"] is False
    assert check["reasons"] == ["config_instrument_mismatch"]


def test_exposure_uses_config_defaults_and_validates(store: Store) -> None:
    from astrovault.exposures import create_exposure, list_exposures
    from astrovault.run_targets import add_run_target
    from tests.test_exposures import exposure, seed_run_with_target

    seed_run_with_target(store)
    make_config(store, readout_mode="binned-2x2")
    # Draft config cannot be referenced.
    with raises_code(StateError, "config_not_active", 1):
        exposure(store, config_code="cfg-1")
    activate_config(store, actor=ACTOR, code="cfg-1")
    created = create_exposure(
        store,
        actor=ACTOR,
        run_code="run-1",
        target_code="m31",
        instrument_code="cam-1",
        started_at="2027-03-01T20:05:00Z",
        config_code="cfg-1",
    )
    assert created["duration_seconds"] == 600
    assert created["filter_name"] == "V"
    assert created["readout_mode"] == "binned-2x2"
    assert created["config_code"] == "cfg-1"
    rows, total = list_exposures(store, config_code="cfg-1")
    assert total == 1 and rows[0]["id"] == created["id"]
    # Explicit values win over config defaults.
    explicit = exposure(
        store,
        started_at="2027-03-01T20:20:00Z",
        duration_seconds=60,
        filter_name="R",
        config_code="cfg-1",
    )
    assert explicit["duration_seconds"] == 60 and explicit["filter_name"] == "R"
    # No config and no duration/filter is a validation error, not a default.
    with raises_code(ValidationError, "blank_field", 2):
        create_exposure(
            store,
            actor=ACTOR,
            run_code="run-1",
            target_code="m31",
            instrument_code="cam-1",
            started_at="2027-03-01T21:00:00Z",
        )
    add_run_target(
        store,
        actor=ACTOR,
        run_code="run-1",
        target_code="m42",
        sequence=2,
        planned_minutes=30,
    )


def test_config_check_run_without_instrument_and_cancelled(store: Store) -> None:
    from astrovault.run_lifecycle import cancel_run
    from tests.test_runs import book, seed_network

    allocation_id = seed_network(store)
    book(store, allocation_id, instrument_code=None)
    make_config(store)
    activate_config(store, actor=ACTOR, code="cfg-1")
    check = check_config_for_run(store, code="cfg-1", run_code="run-1")
    assert check["reasons"] == ["run_has_no_instrument"]
    cancel_run(store, actor=ACTOR, code="run-1")
    check = check_config_for_run(store, code="cfg-1", run_code="run-1")
    assert check["reasons"] == ["run_has_no_instrument", "run_not_active"]


def test_exposure_config_without_filter_default_refused(store: Store) -> None:
    from astrovault.exposures import create_exposure
    from tests.test_exposures import seed_run_with_target

    seed_run_with_target(store)
    make_config(store, filter_name=None, readout_mode="fast")
    activate_config(store, actor=ACTOR, code="cfg-1")
    with raises_code(ValidationError, "blank_field", 2):
        create_exposure(
            store,
            actor=ACTOR,
            run_code="run-1",
            target_code="m31",
            instrument_code="cam-1",
            started_at="2027-03-01T20:05:00Z",
            config_code="cfg-1",
        )
    # Explicit readout wins over the config's; filter given explicitly.
    created = create_exposure(
        store,
        actor=ACTOR,
        run_code="run-1",
        target_code="m31",
        instrument_code="cam-1",
        started_at="2027-03-01T20:05:00Z",
        filter_name="R",
        readout_mode="slow",
        config_code="cfg-1",
    )
    assert created["readout_mode"] == "slow" and created["duration_seconds"] == 600
