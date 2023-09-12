import pytest

from astrovault.calibration_plans import (
    create_calibration_plan,
    get_calibration_plan,
    list_calibration_plans,
    set_calibration_plan_status,
)
from astrovault.declarations import INSTRUMENT_STATUSES, INSTRUMENT_TRANSITIONS
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.instruments import create_instrument
from astrovault.registry_common import Page, set_status
from astrovault.store import Store
from tests.conftest import ACTOR


def seed_instrument(store: Store, code: str = "cam-1") -> None:
    create_instrument(store, actor=ACTOR, code=code, name="Camera", kind="imager")


def plan(store: Store, code: str = "flat-nightly", **overrides: object) -> dict:
    kwargs: dict[str, object] = {
        "actor": ACTOR,
        "code": code,
        "instrument_code": "cam-1",
        "kind": "flat",
        "cadence": "nightly",
        "required_count": 10,
        "exposure_seconds": "2.5",
    }
    kwargs.update(overrides)
    return create_calibration_plan(store, **kwargs)  # type: ignore[arg-type]


def test_plan_creation_exact_exposure_and_listing(store: Store) -> None:
    seed_instrument(store)
    created = plan(store, valid_from="2027-03-01", valid_until="2027-03-31")
    assert created["status"] == "active"
    assert created["exposure_ms"] == 2500  # exact integer milliseconds
    assert created["exposure_seconds"] == "2.5"
    assert created["valid_from"] == "2027-03-01"
    assert get_calibration_plan(store, "flat-nightly")["required_count"] == 10
    plan(store, "bias-nightly", kind="bias", exposure_seconds="0.001")
    rows, total = list_calibration_plans(store, instrument_code="cam-1", kind="flat")
    assert total == 1 and rows[0]["code"] == "flat-nightly"
    rows, total = list_calibration_plans(store, page=Page(status="active", search="bias"))
    assert total == 1 and rows[0]["exposure_ms"] == 1
    with pytest.raises(NotFoundError) as caught:
        get_calibration_plan(store, "nope")
    assert caught.value.code == "calibration_plan_not_found"
    with pytest.raises(ConflictError) as caught:
        plan(store)
    assert caught.value.code == "calibration_plan_exists"


def test_plan_validation_rules(store: Store) -> None:
    seed_instrument(store)
    cases = [
        ({"kind": "neon"}, "invalid_choice"),
        ({"cadence": "hourly"}, "invalid_choice"),
        ({"required_count": 0}, "out_of_range"),
        ({"required_count": True}, "invalid_integer"),
        ({"exposure_seconds": "0"}, "out_of_range"),
        ({"exposure_seconds": "-1"}, "out_of_range"),
        ({"exposure_seconds": "0.0001"}, "fractional_milliseconds"),
        ({"valid_from": "2027-04-01", "valid_until": "2027-03-01"}, "invalid_date_range"),
        ({"valid_from": "01/03/2027"}, "invalid_date"),
    ]
    for index, (overrides, code) in enumerate(cases):
        with pytest.raises(ValidationError) as caught:
            plan(store, f"bad-{index}", **overrides)
        assert caught.value.code == code, overrides
        assert caught.value.exit_code == 2
    with pytest.raises(NotFoundError) as caught:
        plan(store, "ghost", instrument_code="cam-9")
    assert caught.value.code == "instrument_not_found"
    with pytest.raises(ValidationError) as caught:
        list_calibration_plans(store, kind="neon")
    assert caught.value.code == "invalid_choice"


def test_plan_lifecycle_and_retired_instrument(store: Store) -> None:
    seed_instrument(store)
    plan(store)
    retired = set_calibration_plan_status(store, actor=ACTOR, code="flat-nightly", status="retired")
    assert retired["status"] == "retired"
    with pytest.raises(StateError) as caught:
        set_calibration_plan_status(store, actor=ACTOR, code="flat-nightly", status="retired")
    assert caught.value.code == "already_in_state"
    reactivated = set_calibration_plan_status(
        store, actor=ACTOR, code="flat-nightly", status="active"
    )
    assert reactivated["status"] == "active"
    set_status(
        store,
        actor=ACTOR,
        table="instruments",
        label="instrument",
        code="cam-1",
        status="retired",
        statuses=INSTRUMENT_STATUSES,
        transitions=INSTRUMENT_TRANSITIONS,
        audit_action="instrument.status",
    )
    with pytest.raises(ConflictError) as caught:
        plan(store, "dark-nightly", kind="dark")
    assert caught.value.code == "instrument_retired"
    assert caught.value.exit_code == 1
