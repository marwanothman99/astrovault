import pytest

from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.run_lifecycle import start_run
from astrovault.run_targets import (
    add_run_target,
    list_run_targets,
    mark_run_target,
    remove_run_target,
    reorder_run_targets,
)
from astrovault.store import Store
from astrovault.targets import set_target_status
from tests.conftest import ACTOR
from tests.test_runs import book, seed_network
from tests.test_targets import seed_target


def seed_plan(store: Store) -> None:
    allocation_id = seed_network(store)
    book(store, allocation_id)  # 180-minute window
    seed_target(store, "m31")
    seed_target(store, "m42", name="Orion Nebula", object_type="nebula")


def add(store: Store, target: str, sequence: int, minutes: int = 60) -> dict:
    return add_run_target(
        store,
        actor=ACTOR,
        run_code="run-1",
        target_code=target,
        sequence=sequence,
        planned_minutes=minutes,
    )


def test_plan_add_list_and_conflicts(store: Store) -> None:
    seed_plan(store)
    entry = add(store, "m31", 2, 90)
    assert entry["target_name"] == "Andromeda Galaxy"
    assert entry["status"] == "planned"
    add(store, "m42", 1, 60)
    rows, total = list_run_targets(store, "run-1")
    assert total == 2
    assert [row["target_code"] for row in rows] == ["m42", "m31"]  # sequence order
    with pytest.raises(ConflictError) as caught:
        add(store, "m31", 3, 10)
    assert caught.value.code == "run_target_exists"
    seed_target(store, "m45", name="Pleiades", object_type="cluster")
    with pytest.raises(ConflictError) as caught:
        add(store, "m45", 1, 10)
    assert caught.value.code == "sequence_taken"
    with pytest.raises(ConflictError) as caught:  # 150 planned + 60 > 180 window
        add(store, "m45", 3, 60)
    assert caught.value.code == "planned_exceeds_run_duration"
    set_target_status(store, actor=ACTOR, code="m45", status="retired")
    with pytest.raises(ConflictError) as caught:
        add(store, "m45", 3, 10)
    assert caught.value.code == "target_retired"
    with pytest.raises(NotFoundError):
        list_run_targets(store, "nowhere")


def test_plan_remove_reorder_and_retire_guard(store: Store) -> None:
    seed_plan(store)
    add(store, "m31", 1)
    add(store, "m42", 2)
    with pytest.raises(ConflictError) as caught:  # still planned on a scheduled run
        set_target_status(store, actor=ACTOR, code="m31", status="retired")
    assert caught.value.code == "target_in_use"
    rows, _ = reorder_run_targets(store, actor=ACTOR, run_code="run-1", order="m42,m31")
    assert [(row["target_code"], row["sequence"]) for row in rows] == [("m42", 1), ("m31", 2)]
    for bad_order in ("m42", "m42,m42", "m42,m99", ""):
        with pytest.raises(ValidationError) as caught:
            reorder_run_targets(store, actor=ACTOR, run_code="run-1", order=bad_order)
        assert caught.value.code == "invalid_reorder"
    removed = remove_run_target(store, actor=ACTOR, run_code="run-1", target_code="m31")
    assert removed["target_code"] == "m31"
    with pytest.raises(NotFoundError) as caught:
        remove_run_target(store, actor=ACTOR, run_code="run-1", target_code="m31")
    assert caught.value.code == "run_target_not_found"
    set_target_status(store, actor=ACTOR, code="m31", status="retired")  # now allowed


def test_plan_locked_once_started_and_marking(store: Store) -> None:
    seed_plan(store)
    add(store, "m31", 1)
    add(store, "m42", 2)
    with pytest.raises(StateError) as caught:  # cannot mark before starting
        mark_run_target(store, actor=ACTOR, run_code="run-1", target_code="m31", status="observed")
    assert caught.value.code == "run_not_in_progress"
    start_run(store, actor=ACTOR, code="run-1")
    with pytest.raises(StateError) as caught:
        add(store, "m31", 3, 10)
    assert caught.value.code == "run_not_scheduled"
    with pytest.raises(StateError):
        remove_run_target(store, actor=ACTOR, run_code="run-1", target_code="m31")
    marked = mark_run_target(
        store, actor=ACTOR, run_code="run-1", target_code="m31", status="observed"
    )
    assert marked["status"] == "observed"
    assert (
        mark_run_target(store, actor=ACTOR, run_code="run-1", target_code="m42", status="skipped")[
            "status"
        ]
        == "skipped"
    )
    with pytest.raises(StateError):  # observed cannot jump to skipped
        mark_run_target(store, actor=ACTOR, run_code="run-1", target_code="m31", status="skipped")
