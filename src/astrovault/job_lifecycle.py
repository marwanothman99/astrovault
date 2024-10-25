"""Pipeline job lifecycle: claim, heartbeat, finish, cancel, retry.

Claiming is the concurrency boundary: a worker claims a queued,
unclaimed job whose dependencies have all succeeded, inside the write
transaction with a conditional update as backstop, so two workers
racing for one job produce exactly one winner and one typed conflict.
Only the claiming worker may heartbeat, succeed, or fail the job;
cancellation is an operator action and may come from anyone. Retry
starts a new attempt (``attempt_count`` increments) only from failed
and only while attempts remain.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import JOB_TRANSITIONS
from astrovault.errors import ConflictError, StateError
from astrovault.pipeline_jobs import _check_not_before, _moment, enrich_job, job_blockers
from astrovault.store import Row, Store


def _enriched(store: Store, code: str) -> Row:
    return enrich_job(store.fetch("pipeline_jobs", code, "job"))


def _apply(
    store: Store,
    *,
    actor: str,
    code: str,
    values: dict[str, object],
    action: str,
    detail: dict[str, object],
) -> Row:
    """Update one job, audit the change, and return it enriched."""
    rc.update_row(store, "pipeline_jobs", code, values)
    store.audit(actor, action, "job", code, detail)
    return _enriched(store, code)


def _claim_row(store: Store, *, actor: str, job: Row, at: str | None) -> Row:
    """Claim one queued job inside the caller's transaction."""
    code = str(job["code"])
    if job["status"] != "queued" or job["claimed_by"] is not None:
        raise ConflictError(
            f"job {code} is {job['status']}"
            + (f", claimed by {job['claimed_by']}" if job["claimed_by"] else ""),
            code="job_already_claimed",
        )
    blockers = job_blockers(store, code)
    if blockers:
        listing = ", ".join(f"{b['code']} ({b['status']})" for b in blockers)
        raise ConflictError(
            f"job {code} is blocked by unfinished dependencies: {listing}",
            code="job_dependencies_unfinished",
        )
    moment = _moment(at, "at")
    _check_not_before(moment, str(job["queued_at"]), "claim time")
    cursor = store.conn.execute(
        "UPDATE pipeline_jobs SET status = 'running', claimed_by = ?, "
        "started_at = ?, heartbeat_at = ?, updated_at = ? "
        "WHERE code = ? AND status = 'queued' AND claimed_by IS NULL",
        (actor, v.format_datetime(moment), v.format_datetime(moment), rc.now_text(), code),
    )
    if cursor.rowcount != 1:  # pragma: no cover - write lock serialises claims
        raise ConflictError(f"job {code} was claimed first", code="job_already_claimed")
    store.audit(actor, "job.claim", "job", code, {"worker": actor})
    return _enriched(store, code)


def claim_job(store: Store, *, actor: str, code: str, at: str | None = None) -> Row:
    """Claim one queued job as the calling worker actor."""
    actor, code = v.require_actor_code(actor, code)
    with store.transaction():
        job = store.fetch("pipeline_jobs", code, "job")
        return _claim_row(store, actor=actor, job=job, at=at)


def claim_next_job(store: Store, *, actor: str, at: str | None = None) -> dict[str, object]:
    """Claim the highest-priority unblocked queued job, if any."""
    actor = v.require_actor(actor)
    with store.transaction():
        candidates = store.query(
            "SELECT j.* FROM pipeline_jobs j WHERE j.status = 'queued' "
            "AND j.claimed_by IS NULL AND NOT EXISTS ("
            "SELECT 1 FROM job_dependencies d JOIN pipeline_jobs dep "
            "ON dep.code = d.depends_on_code WHERE d.job_code = j.code "
            "AND dep.status != 'succeeded') "
            "ORDER BY CASE j.priority WHEN 'critical' THEN 0 WHEN 'high' THEN 1 "
            "WHEN 'normal' THEN 2 ELSE 3 END, j.queued_at, j.code LIMIT 1"
        )
        if not candidates:
            queued = store.query_one(
                "SELECT COUNT(*) AS n FROM pipeline_jobs WHERE status = 'queued'"
            )
            return {
                "claimed": None,
                "queued_jobs": int(queued["n"]) if queued else 0,
                "reason": "no_unblocked_queued_job",
            }
        job = _claim_row(store, actor=actor, job=candidates[0], at=at)
        return {"claimed": job, "queued_jobs": None, "reason": ""}


def _require_worker(job: Row, actor: str) -> None:
    if job["claimed_by"] != actor:
        raise ConflictError(
            f"job {job['code']} is claimed by {job['claimed_by']}, not {actor}",
            code="job_claimed_by_other",
        )


def heartbeat_job(store: Store, *, actor: str, code: str, at: str | None = None) -> Row:
    actor, code = v.require_actor_code(actor, code)
    with store.transaction():
        job = store.fetch("pipeline_jobs", code, "job")
        if job["status"] != "running":
            raise StateError(
                f"job {code} is {job['status']}; only running jobs heartbeat",
                code="job_not_running",
            )
        _require_worker(job, actor)
        moment = _moment(at, "at")
        _check_not_before(moment, job["heartbeat_at"] or job["started_at"], "heartbeat")
        rc.update_row(store, "pipeline_jobs", code, {"heartbeat_at": v.format_datetime(moment)})
        return _enriched(store, code)


def _finish(
    store: Store,
    *,
    actor: str,
    code: str,
    status: str,
    at: str | None,
    values: dict[str, object],
    detail: dict[str, object],
    worker_only: bool = True,
) -> Row:
    with store.transaction():
        job = store.fetch("pipeline_jobs", code, "job")
        rc.check_transition(str(job["status"]), status, JOB_TRANSITIONS, "job")
        if worker_only:
            _require_worker(job, actor)
        moment = _moment(at, "at")
        _check_not_before(moment, job["started_at"] or job["queued_at"], "finish time")
        return _apply(
            store,
            actor=actor,
            code=code,
            values={"status": status, "finished_at": v.format_datetime(moment), **values},
            action=f"job.{status}",
            detail=detail,
        )


def succeed_job(
    store: Store,
    *,
    actor: str,
    code: str,
    output_product_code: str | None = None,
    at: str | None = None,
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    output_product_code = v.optional_code(output_product_code, "output_product_code")
    with store.transaction():
        job = store.fetch("pipeline_jobs", code, "job")
        if output_product_code is not None:
            store.fetch("data_products", output_product_code, "product")
            if output_product_code == job["product_code"]:
                raise ConflictError(
                    f"output product {output_product_code} is the job's input",
                    code="job_output_is_input",
                )
        return _finish(
            store,
            actor=actor,
            code=code,
            status="succeeded",
            at=at,
            values={"output_product_code": output_product_code, "failure_reason": ""},
            detail={"output_product": output_product_code, "attempt": job["attempt_count"]},
        )


def fail_job(store: Store, *, actor: str, code: str, reason: str, at: str | None = None) -> Row:
    actor, code = v.require_actor_code(actor, code)
    reason = v.require_text(reason, "reason")
    return _finish(
        store,
        actor=actor,
        code=code,
        status="failed",
        at=at,
        values={"failure_reason": reason, "last_failure_reason": reason},
        detail={"reason": reason},
    )


def cancel_job(
    store: Store, *, actor: str, code: str, reason: str = "", at: str | None = None
) -> Row:
    """Cancel a queued or running job; any operator actor may cancel."""
    actor, code = v.require_actor_code(actor, code)
    reason = v.optional_text(reason, "reason")
    return _finish(
        store,
        actor=actor,
        code=code,
        status="cancelled",
        at=at,
        values={"failure_reason": reason},
        detail={"reason": reason},
        worker_only=False,
    )


def retry_job(store: Store, *, actor: str, code: str, at: str | None = None) -> Row:
    """Queue a failed job for its next attempt, attempts permitting."""
    actor, code = v.require_actor_code(actor, code)
    with store.transaction():
        job = store.fetch("pipeline_jobs", code, "job")
        rc.check_transition(str(job["status"]), "queued", JOB_TRANSITIONS, "job")
        if int(job["attempt_count"]) >= int(job["max_attempts"]):
            raise ConflictError(
                f"job {code} has used all {job['max_attempts']} attempt(s)",
                code="job_attempts_exhausted",
            )
        moment = _moment(at, "at")
        _check_not_before(moment, job["finished_at"], "retry time")
        return _apply(
            store,
            actor=actor,
            code=code,
            values={
                "status": "queued",
                "attempt_count": int(job["attempt_count"]) + 1,
                "queued_at": v.format_datetime(moment),
                "started_at": None,
                "finished_at": None,
                "claimed_by": None,
                "heartbeat_at": None,
                "failure_reason": "",
            },
            action="job.retry",
            detail={
                "attempt": int(job["attempt_count"]) + 1,
                "last_failure_reason": job["last_failure_reason"],
            },
        )
