"""Arc lamps: lifetime arithmetic, lifecycle, and the usage log.

Hand-computed expectations: a 100-hour lamp rates 6000 minutes;
5400 used minutes is exactly 9000 bps (near lifetime), 6001 is
over lifetime with -1 remaining.

Lifetime oracles: one hundred hours is six thousand minutes,
ninety percent is five thousand four hundred, and one minute
past the rating leaves minus one remaining.  Those three
numbers anchor the near-lifetime flag, the basis-point floor,
and the negative-remaining rule.  Status-transition tests
walk the declared graph edge by edge, including the failed
lamp that returns through spare, because a transition table
edited without a test is a transition table nobody verified.
"""

from astrovault import arc_lamps, instruments
from astrovault.arc_lamps import (
    create_lamp,
    get_lamp,
    list_lamp_usage,
    list_lamps,
    record_lamp_usage,
    set_lamp_status,
    update_lamp,
)
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.registry_common import Page
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code
from tests.spectroscopy_seed import insert_exposure, make_lamp


def test_create_lamp_lifetime_arithmetic(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    lamp = make_lamp(store, used_minutes=5400)
    assert lamp["lifetime_minutes"] == 6000
    assert lamp["remaining_minutes"] == 600
    assert lamp["used_bps"] == 9000
    assert lamp["near_lifetime"] is True and lamp["over_lifetime"] is False
    assert get_lamp(store, "thar-1")["lamp_type"] == "ThAr"
    spare = make_lamp(store, "ne-1", lamp_type="Ne", status="spare", installed_on=None)
    assert spare["used_bps"] == 0 and spare["near_lifetime"] is False


def test_create_lamp_refusals(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    with raises_code(StateError, "instrument_not_spectrograph"):
        make_lamp(store, "bad-1", instrument_code="cam-1")
    with raises_code(NotFoundError, "instrument_not_found"):
        make_lamp(store, "bad-2", instrument_code="ghost-1")
    with raises_code(ValidationError, "invalid_choice"):
        make_lamp(store, "bad-3", lamp_type="thar")
    with raises_code(ValidationError, "out_of_range"):
        make_lamp(store, "bad-4", lifetime_hours=0)
    make_lamp(store)
    with raises_code(ConflictError, "lamp_exists"):
        make_lamp(store)
    instruments.set_instrument_status(store, actor=ACTOR, code="spec-2", status="maintenance")
    instruments.set_instrument_status(store, actor=ACTOR, code="spec-2", status="retired")
    with raises_code(StateError, "instrument_retired"):
        make_lamp(store, "bad-5", instrument_code="spec-2")


def test_lamp_status_lifecycle_and_install_guard(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    make_lamp(store, "ne-1", lamp_type="Ne", status="spare", installed_on=None)
    assert set_lamp_status(store, actor=ACTOR, code="ne-1", status="installed")["status"] == (
        "installed"
    )
    set_lamp_status(store, actor=ACTOR, code="ne-1", status="failed")
    set_lamp_status(store, actor=ACTOR, code="ne-1", status="spare")
    with raises_code(StateError, "already_in_state"):
        set_lamp_status(store, actor=ACTOR, code="ne-1", status="spare")
    set_lamp_status(store, actor=ACTOR, code="ne-1", status="retired")
    with raises_code(StateError, "invalid_transition"):
        set_lamp_status(store, actor=ACTOR, code="ne-1", status="installed")
    # A spare whose spectrograph retired cannot be installed.
    make_lamp(store, "xe-1", lamp_type="Xe", instrument_code="spec-2", status="spare")
    instruments.set_instrument_status(store, actor=ACTOR, code="spec-2", status="maintenance")
    instruments.set_instrument_status(store, actor=ACTOR, code="spec-2", status="retired")
    with raises_code(StateError, "instrument_retired"):
        set_lamp_status(store, actor=ACTOR, code="xe-1", status="installed")


def test_update_lamp_corrections_and_retired_lock(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    make_lamp(store)
    updated = update_lamp(store, actor=ACTOR, code="thar-1", lifetime_hours=120)
    assert updated["lifetime_minutes"] == 7200
    cleared = update_lamp(store, actor=ACTOR, code="thar-1", installed_on="")
    assert cleared["installed_on"] is None
    noted = update_lamp(store, actor=ACTOR, code="thar-1", notes="bright")
    assert noted["notes"] == "bright"
    with raises_code(ValidationError, "no_changes"):
        update_lamp(store, actor=ACTOR, code="thar-1")
    set_lamp_status(store, actor=ACTOR, code="thar-1", status="retired")
    with raises_code(StateError, "lamp_retired"):
        update_lamp(store, actor=ACTOR, code="thar-1", lifetime_hours=200)
    assert update_lamp(store, actor=ACTOR, code="thar-1", notes="disposed")["notes"] == "disposed"
    # Retired lamps never flag near-lifetime, however used.
    make_lamp(store, "old-1", used_minutes=5999)
    set_lamp_status(store, actor=ACTOR, code="old-1", status="retired")
    assert get_lamp(store, "old-1")["near_lifetime"] is False


def test_list_lamps_filters(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    make_lamp(store)
    make_lamp(store, "ne-1", lamp_type="Ne", status="spare")
    make_lamp(store, "thar-2", instrument_code="spec-2")
    rows, total = list_lamps(store)
    assert total == 3 and [row["code"] for row in rows] == ["ne-1", "thar-1", "thar-2"]
    rows, total = list_lamps(store, lamp_type="ThAr")
    assert total == 2
    rows, total = list_lamps(store, instrument_code="spec-2")
    assert total == 1 and rows[0]["code"] == "thar-2"
    rows, total = list_lamps(store, Page(status="spare"))
    assert total == 1
    with raises_code(NotFoundError, "instrument_not_found"):
        list_lamps(store, instrument_code="ghost-1")
    with raises_code(ValidationError, "invalid_choice"):
        list_lamps(store, lamp_type="thar")
    with raises_code(NotFoundError, "lamp_not_found"):
        get_lamp(store, "ghost-1")


def test_record_usage_accumulates_and_reports(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    make_lamp(store, used_minutes=5990)
    exposure_id = insert_exposure(store, "spec-1")
    entry = record_lamp_usage(
        store,
        actor=ACTOR,
        code="thar-1",
        used_at="2027-03-01T19:00:00Z",
        minutes=11,
        exposure_id=exposure_id,
    )
    assert entry["lamp_used_minutes"] == 6001
    assert entry["lamp_remaining_minutes"] == -1
    assert entry["lamp_over_lifetime"] is True and entry["lamp_near_lifetime"] is True
    assert get_lamp(store, "thar-1")["used_minutes"] == 6001
    rows, total = list_lamp_usage(store, "thar-1")
    assert total == 1 and rows[0]["minutes"] == 11
    audit = store.query_one("SELECT action, entity FROM audit_log WHERE action = 'lamp.usage'")
    assert audit is not None and audit["entity"] == "lamp"


def test_record_usage_refusals(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    make_lamp(store, "ne-1", lamp_type="Ne", status="spare")
    with raises_code(StateError, "lamp_not_installed"):
        record_lamp_usage(
            store, actor=ACTOR, code="ne-1", used_at="2027-03-01T19:00:00Z", minutes=5
        )
    make_lamp(store)
    record_lamp_usage(store, actor=ACTOR, code="thar-1", used_at="2027-03-01T19:00:00Z", minutes=5)
    with raises_code(ConflictError, "lamp_usage_exists"):
        record_lamp_usage(
            store, actor=ACTOR, code="thar-1", used_at="2027-03-01T19:00:00Z", minutes=5
        )
    cam_exposure = insert_exposure(store, "cam-1")
    with raises_code(StateError, "exposure_mismatch"):
        record_lamp_usage(
            store,
            actor=ACTOR,
            code="thar-1",
            used_at="2027-03-01T20:00:00Z",
            minutes=5,
            exposure_id=cam_exposure,
        )
    with raises_code(NotFoundError, "exposure_not_found"):
        record_lamp_usage(
            store,
            actor=ACTOR,
            code="thar-1",
            used_at="2027-03-01T21:00:00Z",
            minutes=5,
            exposure_id=999,
        )
    with raises_code(ValidationError, "out_of_range"):
        record_lamp_usage(
            store, actor=ACTOR, code="thar-1", used_at="2027-03-01T22:00:00Z", minutes=0
        )
    with raises_code(NotFoundError, "lamp_not_found"):
        list_lamp_usage(store, "ghost-1")
    assert arc_lamps.MAX_USED_MINUTES > 0
    assert create_lamp is not None
