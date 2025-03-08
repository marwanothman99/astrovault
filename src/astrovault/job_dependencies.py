"""Pipeline job dependencies: cycle-safe edges, blockers, graph, staleness.

An edge ``job -> depends_on`` means the job may not be claimed until
the dependency has succeeded. Edges are added and removed only while
the job is queued (a running job's prerequisites are history), and an
edge that would close a cycle is refused by walking the dependency's
own prerequisites inside the write transaction. The graph report is
set-based: nodes and edges in two queries, roots/leaves/blocked
derived from them, optionally restricted to one job's prerequisite
closure. Staleness reports running jobs whose heartbeat (or start, if
no heartbeat yet) is older than a threshold, for worker supervision.
"""

from __future__ import annotations

import datetime as dt

from astrovault import registry_common as rc
from astrovault.errors import conflict, missing, state
from astrovault.pipeline_jobs import enrich_job, job_blockers
from astrovault.store import Row, Store
from astrovault.validation_dates import (
    format_datetime,
    parse_datetime,
    utc_now,
)
from astrovault.validation_numbers import require_int
from astrovault.validation_text import (
    require_actor_code,
    require_code,
)

MAX_GRAPH_NODES = 5000


def _prerequisite_closure(store: Store, roots: list[str]) -> set[str]:
    """Roots plus every transitive prerequisite, walked set-wise per node."""
    seen: set[str] = set()
    frontier = list(roots)
    while frontier:
        current = frontier.pop()
        if current in seen:
            continue
        seen.add(current)
        rows = store.query(
            "SELECT depends_on_code FROM job_dependencies WHERE job_code = ?", (current,)
        )
        frontier.extend(str(row["depends_on_code"]) for row in rows)
    return seen


def _would_cycle(store: Store, code: str, depends_on_code: str) -> bool:
    """True when ``depends_on_code`` already (transitively) needs ``code``."""
    return code in _prerequisite_closure(store, [depends_on_code])


def _require_queued(store: Store, code: str) -> Row:
    """Fetch a job that may still change its dependencies, or refuse."""
    job = store.fetch("pipeline_jobs", code, "job")
    if job["status"] != "queued":
        raise state(
            "job_not_queued",
            f"job {code} is {job['status']}; dependencies change only " "while it is queued",
        )
    return job


def _edge_args(actor: str, code: str, depends_on_code: str) -> tuple[str, str, str]:
    actor, code = require_actor_code(actor, code)
    return actor, code, require_code(depends_on_code, "depends_on_code")


def _edge_report(store: Store, code: str, depends_on_code: str, **extra: object) -> Row:
    return {
        "job_code": code,
        "depends_on_code": depends_on_code,
        **extra,
        "blockers": job_blockers(store, code),
    }


def add_dependency(store: Store, *, actor: str, code: str, depends_on_code: str) -> Row:
    actor, code, depends_on_code = _edge_args(actor, code, depends_on_code)
    if code == depends_on_code:
        raise conflict("job_dependency_self", f"job {code} cannot depend on itself")
    with store.transaction():
        _require_queued(store, code)
        dependency = store.fetch("pipeline_jobs", depends_on_code, "job")
        existing = store.query_one(
            "SELECT job_code FROM job_dependencies " "WHERE job_code = ? AND depends_on_code = ?",
            (code, depends_on_code),
        )
        if existing is not None:
            raise conflict(
                "job_dependency_exists", f"job {code} already depends on {depends_on_code}"
            )
        if _would_cycle(store, code, depends_on_code):
            raise conflict(
                "job_dependency_cycle",
                f"job {code} depending on {depends_on_code} would close a cycle",
            )
        rc.insert_row(
            store,
            "job_dependencies",
            {"job_code": code, "depends_on_code": depends_on_code},
            stamp_updated=False,
        )
        store.audit_action(actor, "job.depend", code, depends_on=depends_on_code)
        return _edge_report(store, code, depends_on_code, depends_on_status=dependency["status"])


def remove_dependency(store: Store, *, actor: str, code: str, depends_on_code: str) -> Row:
    actor, code, depends_on_code = _edge_args(actor, code, depends_on_code)
    with store.transaction():
        _require_queued(store, code)
        cursor = store.conn.execute(
            "DELETE FROM job_dependencies WHERE job_code = ? AND depends_on_code = ?",
            (code, depends_on_code),
        )
        if cursor.rowcount != 1:
            raise missing(
                "job_dependency_not_found", f"job {code} does not depend on {depends_on_code}"
            )
        store.audit_action(actor, "job.undepend", code, depends_on=depends_on_code)
        return _edge_report(store, code, depends_on_code)


def list_dependencies(store: Store, code: str) -> dict[str, object]:
    """One job's prerequisites with statuses, plus its current blockers."""
    code = require_code(code)
    job = store.fetch("pipeline_jobs", code, "job")
    rows = store.query(
        "SELECT d.depends_on_code AS code, j.status, j.priority, "
        "j.pipeline_name, d.created_at FROM job_dependencies d "
        "JOIN pipeline_jobs j ON j.code = d.depends_on_code "
        "WHERE d.job_code = ? ORDER BY d.depends_on_code",
        (code,),
    )
    dependents = store.query(
        "SELECT job_code AS code FROM job_dependencies "
        "WHERE depends_on_code = ? ORDER BY job_code",
        (code,),
    )
    blockers = job_blockers(store, code)
    return {
        "job": enrich_job(job),
        "dependencies": rows,
        "dependents": [str(row["code"]) for row in dependents],
        "blockers": blockers,
        "claimable": job["status"] == "queued" and not blockers,
    }


def dependency_graph(
    store: Store, *, root_code: str | None = None, limit: int = 500
) -> dict[str, object]:
    """Nodes, edges, roots, leaves, and blocked jobs for the job graph."""
    limit = require_int(limit, "limit", minimum=1, maximum=MAX_GRAPH_NODES)
    keep: set[str] | None = None
    if root_code is not None:
        root_code = require_code(root_code, "root_code")
        store.fetch("pipeline_jobs", root_code, "job")
        keep = _prerequisite_closure(store, [root_code])
    nodes = store.query(
        "SELECT code, status, priority, pipeline_name, attempt_count, "
        "max_attempts, claimed_by FROM pipeline_jobs ORDER BY code LIMIT ?",
        (limit + 1,),
    )
    truncated = len(nodes) > limit
    nodes = nodes[:limit]
    if keep is not None:
        nodes = [node for node in nodes if str(node["code"]) in keep]
        truncated = truncated or len(keep) > len(nodes)
    codes = {str(node["code"]) for node in nodes}
    edges = [
        {"job_code": str(row["job_code"]), "depends_on_code": str(row["depends_on_code"])}
        for row in store.query(
            "SELECT job_code, depends_on_code FROM job_dependencies "
            "ORDER BY job_code, depends_on_code"
        )
        if str(row["job_code"]) in codes and str(row["depends_on_code"]) in codes
    ]
    has_prerequisite = {edge["job_code"] for edge in edges}
    is_prerequisite = {edge["depends_on_code"] for edge in edges}
    status_by_code = {str(node["code"]): str(node["status"]) for node in nodes}
    blocked = sorted(
        {
            edge["job_code"]
            for edge in edges
            if status_by_code[edge["depends_on_code"]] != "succeeded"
            and status_by_code[edge["job_code"]] == "queued"
        }
    )
    return {
        "root_code": root_code,
        "nodes": nodes,
        "edges": edges,
        "roots": sorted(codes - has_prerequisite),
        "leaves": sorted(codes - is_prerequisite),
        "blocked": blocked,
        "node_count": len(nodes),
        "edge_count": len(edges),
        "truncated": truncated,
    }


def stale_jobs(
    store: Store, *, as_of: str | None = None, older_than_minutes: int = 30, limit: int = 100
) -> dict[str, object]:
    """Running jobs with no heartbeat inside the threshold window."""
    moment = parse_datetime(as_of, "as_of") if as_of else utc_now().replace(microsecond=0)
    older_than_minutes = require_int(
        older_than_minutes, "older_than_minutes", minimum=1, maximum=100_000
    )
    limit = require_int(limit, "limit", minimum=1, maximum=500)
    cutoff = format_datetime(moment - dt.timedelta(minutes=older_than_minutes))
    rows = store.query(
        "SELECT * FROM pipeline_jobs WHERE status = 'running' "
        "AND COALESCE(heartbeat_at, started_at) < ? "
        "ORDER BY COALESCE(heartbeat_at, started_at), code LIMIT ?",
        (cutoff, limit),
    )
    jobs = []
    for row in rows:
        last_seen = str(row["heartbeat_at"] or row["started_at"])
        enriched = enrich_job(row)
        enriched["last_seen_at"] = last_seen
        enriched["stale_seconds"] = int(
            (moment - parse_datetime(last_seen, "last_seen_at")).total_seconds()
        )
        jobs.append(enriched)
    return {
        "as_of": format_datetime(moment),
        "older_than_minutes": older_than_minutes,
        "stale": jobs,
        "stale_count": len(jobs),
    }
