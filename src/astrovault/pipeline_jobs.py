"""Data pipeline jobs: queued work over products, exposures, and runs.

A job references at least one input — a data product, an exposure, or
an observing run — and the references must agree with each other (an
exposure's run, a product's exposure/run); omitted run/exposure links
are derived from the given provenance the way products derive theirs.
Lifecycle: ``queued -> running -> succeeded/failed/cancelled``, with
``failed -> queued`` only through retry, which starts a new attempt
(``attempt_count`` increments, bounded by ``max_attempts``).

Claiming is the concurrency boundary: a worker claims a queued,
unclaimed job whose dependencies have all succeeded, inside the write
transaction with a conditional update as backstop, so two workers
racing for one job produce exactly one winner and one typed conflict.
Only the claiming worker may heartbeat, succeed, or fail the job;
cancellation is an operator action and may come from anyone. All
timestamps are UTC text; durations derive as exact integer seconds.
"""

from __future__ import annotations

import datetime as dt

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import JOB_PRIORITIES, JOB_STATUSES
from astrovault.errors import ConflictError, NotFoundError, ValidationError
from astrovault.store import Row, Store

MAX_ATTEMPTS = 100


def enrich_job(row: Row) -> Row:
    """Attach derived queue-wait and run durations in exact seconds."""
    queued = v.parse_datetime(str(row["queued_at"]), "queued_at")
    started = v.parse_datetime(str(row["started_at"]), "started_at") if row["started_at"] else None
    finished = (
        v.parse_datetime(str(row["finished_at"]), "finished_at") if row["finished_at"] else None
    )
    row["queue_wait_seconds"] = int((started - queued).total_seconds()) if started else None
    row["duration_seconds"] = (
        int((finished - started).total_seconds()) if started and finished else None
    )
    row["attempts_remaining"] = int(row["max_attempts"]) - int(row["attempt_count"])
    return row


def _moment(at: str | None, field: str) -> dt.datetime:
    return v.parse_datetime(at, field) if at else v.utc_now().replace(microsecond=0)


def _check_not_before(moment: dt.datetime, floor: str | None, what: str) -> None:
    if floor is not None and moment < v.parse_datetime(floor, what):
        raise ValidationError(
            f"{what} {v.format_datetime(moment)} is before {floor}",
            code="timestamp_out_of_order",
        )


def _resolve_references(
    store: Store,
    *,
    product_code: str | None,
    exposure_id: int | None,
    run_code: str | None,
) -> tuple[str | None, int | None, str | None]:
    """Validate job provenance references and derive omitted links."""
    if product_code is None and exposure_id is None and run_code is None:
        raise ValidationError(
            "a job needs an input: give --product, --exposure, or --run",
            code="job_input_required",
        )
    exposure = None
    if exposure_id is not None:
        exposure = store.query_one("SELECT * FROM exposures WHERE id = ?", (exposure_id,))
        if exposure is None:
            raise NotFoundError(f"exposure not found: {exposure_id}", code="exposure_not_found")
        if run_code is not None and exposure["run_code"] != run_code:
            raise ConflictError(
                f"exposure {exposure_id} belongs to run {exposure['run_code']}, " f"not {run_code}",
                code="job_run_mismatch",
            )
        run_code = str(exposure["run_code"])
    if product_code is not None:
        product = store.fetch("data_products", product_code, "product")
        if (
            exposure_id is not None
            and product["exposure_id"] is not None
            and int(product["exposure_id"]) != exposure_id
        ):
            raise ConflictError(
                f"product {product_code} came from exposure "
                f"{product['exposure_id']}, not {exposure_id}",
                code="job_exposure_mismatch",
            )
        if run_code is not None and product["run_code"] != run_code:
            raise ConflictError(
                f"product {product_code} belongs to run {product['run_code']}, " f"not {run_code}",
                code="job_run_mismatch",
            )
        if exposure_id is None and product["exposure_id"] is not None:
            exposure_id = int(product["exposure_id"])
        run_code = run_code or (str(product["run_code"]) if product["run_code"] else None)
    if run_code is not None:
        store.fetch("observing_runs", run_code, "run")
    return product_code, exposure_id, run_code


def create_job(
    store: Store,
    *,
    actor: str,
    code: str,
    pipeline_name: str,
    pipeline_version: str,
    product_code: str | None = None,
    exposure_id: int | None = None,
    run_code: str | None = None,
    priority: str = "normal",
    max_attempts: int = 3,
    queued_at: str | None = None,
    depends_on: tuple[str, ...] = (),
    notes: str = "",
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    values: dict[str, object] = {
        "code": code,
        "pipeline_name": v.require_text(pipeline_name, "pipeline_name", max_length=200),
        "pipeline_version": v.require_text(pipeline_version, "pipeline_version", max_length=64),
        "status": "queued",
        "priority": v.require_choice(priority, JOB_PRIORITIES, "priority"),
        "queued_at": v.format_datetime(_moment(queued_at, "queued_at")),
        "attempt_count": 1,
        "max_attempts": v.require_int(
            max_attempts, "max_attempts", minimum=1, maximum=MAX_ATTEMPTS
        ),
        "notes": v.optional_text(notes, "notes"),
    }
    product_code = v.optional_code(product_code, "product_code")
    run_code = v.optional_code(run_code, "run_code")
    if exposure_id is not None:
        exposure_id = v.require_int(exposure_id, "exposure_id", minimum=1, maximum=10**12)
    dependencies = tuple(dict.fromkeys(v.require_code(item, "depends_on") for item in depends_on))
    if code in dependencies:
        raise ValidationError(f"job {code} cannot depend on itself", code="job_dependency_self")
    with store.transaction():
        rc.ensure_absent(store, "pipeline_jobs", code, "job")
        product_code, exposure_id, run_code = _resolve_references(
            store,
            product_code=product_code,
            exposure_id=exposure_id,
            run_code=run_code,
        )
        for dependency in dependencies:
            store.fetch("pipeline_jobs", dependency, "job")
        values.update(product_code=product_code, exposure_id=exposure_id, run_code=run_code)
        rc.insert_row(store, "pipeline_jobs", values)
        for dependency in dependencies:
            rc.insert_row(
                store,
                "job_dependencies",
                {"job_code": code, "depends_on_code": dependency},
                stamp_updated=False,
            )
        store.audit(
            actor,
            "job.create",
            "job",
            code,
            {
                "pipeline": values["pipeline_name"],
                "priority": values["priority"],
                "product": product_code,
                "exposure": exposure_id,
                "run": run_code,
                "depends_on": list(dependencies),
            },
        )
        return enrich_job(store.fetch("pipeline_jobs", code, "job"))


def get_job(store: Store, code: str) -> Row:
    return enrich_job(store.fetch("pipeline_jobs", v.require_code(code), "job"))


def list_jobs(
    store: Store,
    *,
    status: str | None = None,
    priority: str | None = None,
    pipeline_name: str | None = None,
    run_code: str | None = None,
    product_code: str | None = None,
    claimed_by: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    """Jobs in queue order: priority first, then oldest queued."""
    rows, total = rc.paged_table(
        store,
        "pipeline_jobs",
        where=(
            "WHERE (:status IS NULL OR status = :status) "
            "AND (:priority IS NULL OR priority = :priority) "
            "AND (:pipeline IS NULL OR pipeline_name = :pipeline) "
            "AND (:run IS NULL OR run_code = :run) "
            "AND (:product IS NULL OR product_code = :product) "
            "AND (:worker IS NULL OR claimed_by = :worker)"
        ),
        params={
            "status": v.optional_choice(status, JOB_STATUSES, "status"),
            "priority": v.optional_choice(priority, JOB_PRIORITIES, "priority"),
            "pipeline": (
                v.require_text(pipeline_name, "pipeline_name", max_length=200)
                if pipeline_name
                else None
            ),
            "run": v.optional_code(run_code, "run_code"),
            "product": v.optional_code(product_code, "product_code"),
            "worker": v.require_text(claimed_by, "claimed_by") if claimed_by else None,
        },
        order_by=(
            "CASE priority WHEN 'critical' THEN 0 WHEN 'high' THEN 1 "
            "WHEN 'normal' THEN 2 ELSE 3 END, queued_at, code"
        ),
        limit=limit,
        offset=offset,
    )
    return [enrich_job(row) for row in rows], total


def job_blockers(store: Store, code: str) -> list[Row]:
    """Dependencies that have not succeeded, in code order."""
    return store.query(
        "SELECT d.depends_on_code AS code, j.status FROM job_dependencies d "
        "JOIN pipeline_jobs j ON j.code = d.depends_on_code "
        "WHERE d.job_code = ? AND j.status != 'succeeded' "
        "ORDER BY d.depends_on_code",
        (code,),
    )
