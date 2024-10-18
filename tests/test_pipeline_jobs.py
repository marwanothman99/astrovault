"""Pipeline jobs: references, claim race, dependencies, retry limits."""

import threading
from pathlib import Path

from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.job_dependencies import (
    add_dependency,
    dependency_graph,
    list_dependencies,
    remove_dependency,
    stale_jobs,
)
from astrovault.job_lifecycle import (
    cancel_job,
    claim_job,
    claim_next_job,
    fail_job,
    heartbeat_job,
    retry_job,
    succeed_job,
)
from astrovault.pipeline_jobs import create_job, get_job, list_jobs
from astrovault.products import create_product
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code
from tests.test_exposures import exposure, seed_run_with_target

CHECKSUM = "a" * 64


def seed_job_inputs(store: Store) -> int:
    """run-1 with exposure 1 and product raw-1; returns exposure id."""
    seed_run_with_target(store)
    created = exposure(store)
    create_product(
        store,
        actor=ACTOR,
        code="raw-1",
        product_type="raw",
        pipeline_name="ingest",
        pipeline_version="1.0",
        file_path="raw/1.fits",
        size_bytes=1000,
        checksum_sha256=CHECKSUM,
        exposure_id=int(created["id"]),
    )
    create_product(
        store,
        actor=ACTOR,
        code="red-1",
        product_type="reduced",
        pipeline_name="reduce",
        pipeline_version="2.0",
        file_path="red/1.fits",
        size_bytes=900,
        checksum_sha256="b" * 64,
        run_code="run-1",
        derived_from_code="raw-1",
    )
    return int(created["id"])


def make_job(store: Store, code: str = "job-1", **overrides: object) -> dict:
    kwargs: dict[str, object] = {
        "actor": ACTOR,
        "code": code,
        "pipeline_name": "reduce",
        "pipeline_version": "2.0",
        "product_code": "raw-1",
        "queued_at": "2027-03-02T00:00:00Z",
    }
    kwargs.update(overrides)
    return create_job(store, **kwargs)  # type: ignore[arg-type]


def test_create_derives_references_and_queue_order(store: Store) -> None:
    exposure_id = seed_job_inputs(store)
    job = make_job(store, priority="low")
    assert job["status"] == "queued" and job["attempt_count"] == 1
    assert job["exposure_id"] == exposure_id and job["run_code"] == "run-1"
    assert job["duration_seconds"] is None and job["attempts_remaining"] == 2
    make_job(store, "job-urgent", priority="critical", queued_at="2027-03-02T01:00:00Z")
    make_job(store, "job-run", product_code=None, run_code="run-1")
    rows, total = list_jobs(store, status="queued")
    assert total == 3
    assert [row["code"] for row in rows] == ["job-urgent", "job-run", "job-1"]
    rows, total = list_jobs(store, pipeline_name="reduce", run_code="run-1")
    assert total == 3
    assert get_job(store, "job-1")["priority"] == "low"


def test_create_reference_validation(store: Store) -> None:
    seed_job_inputs(store)
    with raises_code(ValidationError, "job_input_required", 2):
        make_job(store, product_code=None)
    with raises_code(NotFoundError, "product_not_found", 1):
        make_job(store, product_code="ghost-1")
    with raises_code(NotFoundError, "exposure_not_found", 1):
        make_job(store, product_code=None, exposure_id=999)
    with raises_code(ConflictError, "job_run_mismatch", 1):
        make_job(store, run_code="run-2")
    with raises_code(ValidationError, "invalid_choice", 2):
        make_job(store, priority="whenever")
    with raises_code(ValidationError, "out_of_range", 2):
        make_job(store, max_attempts=0)
    make_job(store)
    with raises_code(ConflictError, "job_exists", 1):
        make_job(store)


def test_claim_heartbeat_succeed_with_duration(store: Store) -> None:
    seed_job_inputs(store)
    make_job(store)
    claimed = claim_job(store, actor="worker-1", code="job-1", at="2027-03-02T00:10:00Z")
    assert claimed["status"] == "running" and claimed["claimed_by"] == "worker-1"
    assert claimed["queue_wait_seconds"] == 600
    with raises_code(ConflictError, "job_already_claimed", 1):
        claim_job(store, actor="worker-2", code="job-1")
    with raises_code(ConflictError, "job_claimed_by_other", 1):
        heartbeat_job(store, actor="worker-2", code="job-1")
    beat = heartbeat_job(store, actor="worker-1", code="job-1", at="2027-03-02T00:20:00Z")
    assert beat["heartbeat_at"] == "2027-03-02T00:20:00Z"
    with raises_code(ValidationError, "timestamp_out_of_order", 2):
        heartbeat_job(store, actor="worker-1", code="job-1", at="2027-03-02T00:15:00Z")
    with raises_code(ConflictError, "job_output_is_input", 1):
        succeed_job(store, actor="worker-1", code="job-1", output_product_code="raw-1")
    done = succeed_job(
        store,
        actor="worker-1",
        code="job-1",
        output_product_code="red-1",
        at="2027-03-02T00:40:00Z",
    )
    assert done["status"] == "succeeded" and done["duration_seconds"] == 1800
    assert done["output_product_code"] == "red-1"
    with raises_code(StateError, "job_not_running", 1):
        heartbeat_job(store, actor="worker-1", code="job-1")


def test_two_worker_claim_race_exactly_one_wins(tmp_path: Path) -> None:
    db = tmp_path / "race.db"
    with Store(db) as store:
        seed_job_inputs(store)
        make_job(store)
    barrier = threading.Barrier(2)
    outcomes: list[str] = []

    def race(worker: str) -> None:
        with Store(db) as store:
            barrier.wait(timeout=10)
            try:
                claim_job(store, actor=worker, code="job-1", at="2027-03-02T00:05:00Z")
                outcomes.append(f"{worker}:won")
            except ConflictError as error:
                outcomes.append(f"{worker}:{error.code}")

    threads = [threading.Thread(target=race, args=(name,)) for name in ("worker-1", "worker-2")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert sorted(outcome.split(":")[1] for outcome in outcomes) == [
        "job_already_claimed",
        "won",
    ]
    with Store(db) as store:
        job = get_job(store, "job-1")
        assert job["status"] == "running"
        assert job["claimed_by"] in ("worker-1", "worker-2")


def test_fail_retry_limits_and_cancel(store: Store) -> None:
    seed_job_inputs(store)
    make_job(store, max_attempts=2)
    claim_job(store, actor="worker-1", code="job-1", at="2027-03-02T00:05:00Z")
    with raises_code(ValidationError, "blank_field", 2):
        fail_job(store, actor="worker-1", code="job-1", reason=" ")
    failed = fail_job(
        store, actor="worker-1", code="job-1", reason="disk full", at="2027-03-02T00:15:00Z"
    )
    assert failed["status"] == "failed" and failed["failure_reason"] == "disk full"
    assert failed["duration_seconds"] == 600
    retried = retry_job(store, actor=ACTOR, code="job-1", at="2027-03-02T01:00:00Z")
    assert retried["status"] == "queued" and retried["attempt_count"] == 2
    assert retried["claimed_by"] is None and retried["failure_reason"] == ""
    assert retried["last_failure_reason"] == "disk full"
    claim_job(store, actor="worker-2", code="job-1", at="2027-03-02T01:05:00Z")
    fail_job(store, actor="worker-2", code="job-1", reason="again", at="2027-03-02T01:10:00Z")
    with raises_code(ConflictError, "job_attempts_exhausted", 1):
        retry_job(store, actor=ACTOR, code="job-1")
    with raises_code(StateError, "invalid_transition", 1):
        cancel_job(store, actor=ACTOR, code="job-1")
    make_job(store, "job-2")
    cancelled = cancel_job(
        store, actor=ACTOR, code="job-2", reason="superseded", at="2027-03-02T02:00:00Z"
    )
    assert cancelled["status"] == "cancelled"
    assert cancelled["failure_reason"] == "superseded"


def test_dependencies_block_claim_and_cycle_refused(store: Store) -> None:
    seed_job_inputs(store)
    make_job(store, "job-a")
    make_job(store, "job-b", depends_on=("job-a",))
    make_job(store, "job-c")
    with raises_code(ConflictError, "job_dependencies_unfinished", 1) as caught:
        claim_job(store, actor="worker-1", code="job-b")
    assert "job-a (queued)" in caught.value.message
    detail = list_dependencies(store, "job-b")
    assert detail["claimable"] is False
    assert detail["blockers"] == [{"code": "job-a", "status": "queued"}]
    add_dependency(store, actor=ACTOR, code="job-c", depends_on_code="job-b")
    with raises_code(ConflictError, "job_dependency_cycle", 1):
        add_dependency(store, actor=ACTOR, code="job-a", depends_on_code="job-c")
    with raises_code(ConflictError, "job_dependency_exists", 1):
        add_dependency(store, actor=ACTOR, code="job-b", depends_on_code="job-a")
    with raises_code(ConflictError, "job_dependency_self", 1):
        add_dependency(store, actor=ACTOR, code="job-a", depends_on_code="job-a")
    graph = dependency_graph(store)
    assert graph["roots"] == ["job-a"] and graph["leaves"] == ["job-c"]
    assert graph["blocked"] == ["job-b", "job-c"]
    assert graph["edge_count"] == 2 and graph["truncated"] is False
    rooted = dependency_graph(store, root_code="job-b")
    assert {node["code"] for node in rooted["nodes"]} == {"job-a", "job-b"}  # type: ignore[union-attr]
    # Claim-next skips blocked jobs and takes the unblocked root.
    nxt = claim_next_job(store, actor="worker-1", at="2027-03-02T00:05:00Z")
    assert nxt["claimed"]["code"] == "job-a"  # type: ignore[index]
    empty = claim_next_job(store, actor="worker-2")
    assert empty["claimed"] is None and empty["queued_jobs"] == 2
    succeed_job(store, actor="worker-1", code="job-a", at="2027-03-02T00:30:00Z")
    assert list_dependencies(store, "job-b")["claimable"] is True
    remove_dependency(store, actor=ACTOR, code="job-c", depends_on_code="job-b")
    with raises_code(NotFoundError, "job_dependency_not_found", 1):
        remove_dependency(store, actor=ACTOR, code="job-c", depends_on_code="job-b")


def test_stale_jobs(store: Store) -> None:
    seed_job_inputs(store)
    make_job(store)
    claim_job(store, actor="worker-1", code="job-1", at="2027-03-02T00:05:00Z")
    fresh = stale_jobs(store, as_of="2027-03-02T00:20:00Z", older_than_minutes=30)
    assert fresh["stale_count"] == 0
    stale = stale_jobs(store, as_of="2027-03-02T01:05:00Z", older_than_minutes=30)
    assert stale["stale_count"] == 1
    assert stale["stale"][0]["stale_seconds"] == 3600  # type: ignore[index]
    heartbeat_job(store, actor="worker-1", code="job-1", at="2027-03-02T01:00:00Z")
    assert stale_jobs(store, as_of="2027-03-02T01:05:00Z")["stale_count"] == 0


def test_migration_10_upgrades_schema_9_database(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    """A schema-9 database gains configs/jobs/outbox; exposures keep null config."""
    import astrovault.store as store_module
    from astrovault.schema import LATEST_VERSION, MIGRATIONS

    path = tmp_path / "v09.db"
    monkeypatch.setattr(store_module, "MIGRATIONS", MIGRATIONS[:9])
    monkeypatch.setattr(store_module, "LATEST_VERSION", 9)
    with Store(path) as store:
        assert store.schema_version() == 9
        tables = {
            row["name"]
            for row in store.query("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        assert "pipeline_jobs" not in tables
    monkeypatch.setattr(store_module, "MIGRATIONS", MIGRATIONS)
    monkeypatch.setattr(store_module, "LATEST_VERSION", LATEST_VERSION)
    with Store(path) as store:
        assert store.schema_version() == 10 == LATEST_VERSION
        tables = {
            row["name"]
            for row in store.query("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
        assert {
            "instrument_configs",
            "pipeline_jobs",
            "job_dependencies",
            "notifications",
            "suppressed_emails",
        } <= tables
        columns = {row["name"] for row in store.query("PRAGMA table_info(exposures)")}
        assert "config_code" in columns


def test_job_reference_mismatch_branches(store: Store) -> None:
    from astrovault.exposures import create_exposure

    exposure_id = seed_job_inputs(store)
    other = create_exposure(
        store,
        actor=ACTOR,
        run_code="run-1",
        target_code="m31",
        instrument_code="cam-1",
        started_at="2027-03-01T20:20:00Z",
        duration_seconds=60,
        filter_name="R",
    )
    with raises_code(ConflictError, "job_exposure_mismatch", 1):
        make_job(store, exposure_id=int(other["id"]))
    with raises_code(ValidationError, "job_dependency_self", 2):
        make_job(store, depends_on=("job-1",))
    # Product and its own exposure given together agree and derive the run.
    job = make_job(store, exposure_id=exposure_id)
    assert job["run_code"] == "run-1" and job["exposure_id"] == exposure_id


def test_dependency_diamond_and_non_queued_refusals(store: Store) -> None:
    seed_job_inputs(store)
    for code in ("job-a", "job-b", "job-c", "job-d"):
        make_job(store, code)
    add_dependency(store, actor=ACTOR, code="job-b", depends_on_code="job-a")
    add_dependency(store, actor=ACTOR, code="job-c", depends_on_code="job-a")
    add_dependency(store, actor=ACTOR, code="job-d", depends_on_code="job-b")
    add_dependency(store, actor=ACTOR, code="job-d", depends_on_code="job-c")
    graph = dependency_graph(store, root_code="job-d")
    assert graph["node_count"] == 4 and graph["edge_count"] == 4
    with raises_code(ConflictError, "job_dependency_cycle", 1):
        add_dependency(store, actor=ACTOR, code="job-a", depends_on_code="job-d")
    claim_job(store, actor="worker-1", code="job-a", at="2027-03-02T00:05:00Z")
    with raises_code(StateError, "job_not_queued", 1):
        add_dependency(store, actor=ACTOR, code="job-a", depends_on_code="job-b")
    with raises_code(StateError, "job_not_queued", 1):
        remove_dependency(store, actor=ACTOR, code="job-a", depends_on_code="job-b")
