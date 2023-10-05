import pytest

from astrovault import errors
from astrovault.interlocks import engage_interlock, get_interlock, list_interlocks, release_interlock
from astrovault.registry_common import Page
from astrovault.safety_common import AssetScope
from astrovault.store import Store
from tests.conftest import ACTOR, with_scope_override
from tests.test_maintenance import seed_assets


def engage(store: Store, code: str = "wind-stop", **overrides: object) -> dict:
    kwargs: dict[str, object] = {
        "actor": ACTOR,
        "code": code,
        "scope": AssetScope("site", "cerro-alto"),
        "interlock_type": "wind-limit",
        "reason": "gusts above limit",
    }
    kwargs = with_scope_override(kwargs, overrides)
    return engage_interlock(store, **kwargs)  # type: ignore[arg-type]


def test_engage_release_segregation_and_reengage(store: Store) -> None:
    seed_assets(store)
    interlock = engage(store)
    assert interlock["status"] == "engaged"
    assert interlock["engaged_by"] == ACTOR
    assert interlock["incident_suggested"] is False
    with pytest.raises(errors.ConflictError) as caught:
        engage(store)
    assert caught.value.code == "interlock_already_engaged"
    # The engager cannot release their own interlock, even a manual hold.
    with pytest.raises(errors.PermissionDeniedError) as caught:
        release_interlock(store, actor=ACTOR, code="wind-stop")
    assert caught.value.code == "interlock_release_segregation"
    assert caught.value.exit_code == 1
    released = release_interlock(store, actor="night-ops", code="wind-stop", reason="wind dropped")
    assert released["status"] == "released"
    assert released["released_by"] == "night-ops"
    assert released["released_at"] is not None
    with pytest.raises(errors.StateError):
        release_interlock(store, actor="night-ops", code="wind-stop")
    # A released interlock can be engaged again, clearing the release record.
    again = engage(store, actor="night-ops", reason="gusts returned")
    assert again["status"] == "engaged" and again["released_by"] is None
    assert get_interlock(store, "wind-stop")["reason"] == "gusts returned"
    rows, total = list_interlocks(store, interlock_type="wind-limit", page=Page(status="engaged"))
    assert total == 1 and rows[0]["code"] == "wind-stop"


def test_engage_validation(store: Store) -> None:
    seed_assets(store)
    with pytest.raises(errors.ValidationError):  # reason is required on engage
        engage(store, reason="  ")
    with pytest.raises(errors.ValidationError):
        engage(store, interlock_type="earthquake")
    with pytest.raises(errors.NotFoundError) as caught:
        engage(store, scope_type="instrument", scope_code="tel-1")
    assert caught.value.code == "instrument_not_found"
    with pytest.raises(errors.NotFoundError):
        release_interlock(store, actor="night-ops", code="never-engaged")


def test_engage_flags_in_progress_run(store: Store) -> None:
    from astrovault.run_lifecycle import start_run
    from tests.test_runs import book, seed_network

    allocation_id = seed_network(store)
    book(store, allocation_id)
    start_run(store, actor=ACTOR, code="run-1")
    interlock = engage(
        store,
        "dome-stop",
        scope_type="telescope",
        scope_code="tel-1",
        interlock_type="dome-fault",
        reason="dome shutter fault",
    )
    assert interlock["in_progress_run_codes"] == ["run-1"]
    assert interlock["incident_suggested"] is True
    # The run itself is untouched: safety state flags, it does not rewrite runs.
    from astrovault.runs import get_run

    assert get_run(store, "run-1")["status"] == "in_progress"
