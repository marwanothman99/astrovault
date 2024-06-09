"""Run visibility checks and enforcement at booking/planning time.

Site cerro-alto (-30.2, -70.7): local midnight is about 04:43 UTC, so
02:00-05:00 UTC on 2027-03-02 is deep night and 20:00-23:00 UTC on
2027-03-01 is local afternoon.
"""

from datetime import datetime, timezone

from astrovault import astro, constraints
from astrovault.errors import ConflictError, NotFoundError
from astrovault.run_targets import add_run_target
from astrovault.run_visibility import check_run_visibility
from astrovault.runs import create_run
from astrovault.store import Store
from astrovault.targets import create_target
from tests.conftest import ACTOR, make_target, raises_code
from tests.test_runs import book, seed_network

DARK_START = "2027-03-02T02:00:00Z"
DARK_END = "2027-03-02T05:00:00Z"


def _target_up_at_midnight(store: Store, code: str = "up-1") -> None:
    ra = astro.lst_degrees(datetime(2027, 3, 2, 3, 30, tzinfo=timezone.utc), -70.7)
    create_target(
        store,
        actor=ACTOR,
        code=code,
        name="Up",
        object_type="star",
        ra_deg=ra,
        dec_deg=-30.2,
    )


def _dark_run(store: Store, allocation_id: int, code: str = "run-dark") -> dict:
    return book(store, allocation_id, code=code, starts_at=DARK_START, ends_at=DARK_END)


def test_check_visibility_ok_in_darkness(store: Store) -> None:
    allocation_id = seed_network(store)
    _dark_run(store, allocation_id)
    _target_up_at_midnight(store)
    add_run_target(
        store,
        actor=ACTOR,
        run_code="run-dark",
        target_code="up-1",
        sequence=1,
        planned_minutes=60,
    )
    report = check_run_visibility(store, "run-dark")
    assert report["ok"] is True and report["violation_count"] == 0
    assert report["site_code"] == "cerro-alto"
    assert report["proposal_code"] == "prop-1"
    target = report["targets"][0]  # type: ignore[index]
    assert target["ok"] is True
    assert len(target["evaluations"]) == 3
    assert target["evaluations"][1]["altitude_deg"] > 80.0


def test_check_visibility_violations_in_daylight(store: Store) -> None:
    allocation_id = seed_network(store)
    book(store, allocation_id)  # 20:00-23:00 UTC: local afternoon
    _target_up_at_midnight(store)
    add_run_target(
        store,
        actor=ACTOR,
        run_code="run-1",
        target_code="up-1",
        sequence=1,
        planned_minutes=60,
    )
    report = check_run_visibility(store, "run-1")
    assert report["ok"] is False
    codes = {v["code"] for v in report["violations"]}  # type: ignore[union-attr]
    assert "twilight_not_dark" in codes
    assert report["violation_count"] == len(report["violations"])  # type: ignore[arg-type]
    assert all(v["target_code"] == "up-1" for v in report["violations"])  # type: ignore[union-attr]


def test_check_visibility_empty_plan_and_unknown_run(store: Store) -> None:
    allocation_id = seed_network(store)
    _dark_run(store, allocation_id)
    report = check_run_visibility(store, "run-dark")
    assert report["ok"] is True and report["targets"] == []
    assert "no planned targets" in str(report["note"])
    with raises_code(NotFoundError, "run_not_found", 1):
        check_run_visibility(store, "ghost")


def test_enforce_visibility_on_run_create(store: Store) -> None:
    allocation_id = seed_network(store)
    # Daylight window refused under enforcement, allowed without it.
    with raises_code(ConflictError, "visibility_violation", 1):
        book(store, allocation_id, enforce_visibility=True)
    run = _dark_run(store, allocation_id)
    assert run["code"] == "run-dark"
    # The refused creation left nothing behind.
    assert store.exists("observing_runs", "run-1") is False


def test_enforce_visibility_moon_illumination(store: Store) -> None:
    allocation_id = seed_network(store)
    constraints.set_proposal_constraints(
        store, actor=ACTOR, proposal_code="prop-1", max_moon_illumination_percent=0
    )
    # 2027-03-02 Moon is well past new (illumination > 0), so even a dark
    # window violates a zero-illumination profile.
    with raises_code(ConflictError, "visibility_violation", 1):
        create_run(
            store,
            actor=ACTOR,
            code="run-moon",
            allocation_id=allocation_id,
            telescope_code="tel-1",
            observer_code="pi-1",
            starts_at=DARK_START,
            ends_at=DARK_END,
            enforce_visibility=True,
        )


def test_enforce_visibility_on_add_target(store: Store) -> None:
    allocation_id = seed_network(store)
    _dark_run(store, allocation_id)
    _target_up_at_midnight(store)
    entry = add_run_target(
        store,
        actor=ACTOR,
        run_code="run-dark",
        target_code="up-1",
        sequence=1,
        planned_minutes=60,
        enforce_visibility=True,
    )
    assert entry["target_code"] == "up-1"
    # A far-northern target never reaches 20 degrees from cerro-alto.
    make_target(
        store,
        "north-1",
        name="North",
        object_type="star",
        ra_deg=10.0,
        dec_deg=85.0,
        ra_sexagesimal=None,
        dec_sexagesimal=None,
    )
    with raises_code(ConflictError, "visibility_violation", 1):
        add_run_target(
            store,
            actor=ACTOR,
            run_code="run-dark",
            target_code="north-1",
            sequence=2,
            planned_minutes=30,
            enforce_visibility=True,
        )
    # Without enforcement it plans fine; the check report flags it.
    add_run_target(
        store,
        actor=ACTOR,
        run_code="run-dark",
        target_code="north-1",
        sequence=2,
        planned_minutes=30,
    )
    report = check_run_visibility(store, "run-dark")
    assert report["ok"] is False
    codes = {v["code"] for v in report["violations"]}  # type: ignore[union-attr]
    assert "altitude_below_minimum" in codes
