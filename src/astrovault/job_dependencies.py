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
from astrovault import validation as v
from astrovault.errors import ConflictError, NotFoundError, StateError
from astrovault.pipeline_jobs import enrich_job, job_blockers
from astrovault.store import Row, Store

MAX_GRAPH_NODES = 5000


def _would_cycle(store: Store, code: str, depends_on_code: str) -> bool:
    """True when ``depends_on_code`` already (transitively) needs ``code``."""
    seen: set[str] = set()
    frontier = [depends_on_code]
    while frontier:
        current = frontier.pop()
        if current == code:
            return True
        if current in seen:
            continue
        seen.add(current)
        rows = store.query(
            "SELECT depends_on_code FROM job_dependencies WHERE job_code = ?",
            (current,),
        )
        frontier.extend(str(row["depends_on_code"]) for row in rows)
    return False


def add_dependency(store: Store, *, actor: str, code: str, depends_on_code: str) -> Row:
    actor, code = v.require_actor_code(actor, code)
    depends_on_code = v.require_code(depends_on_code, "depends_on_code")
    if code == depends_on_code:
        raise ConflictError(f"job {code} cannot depend on itself", code="job_dependency_self")
    with store.transaction():
        job = store.fetch("pipeline_jobs", code, "job")
        dependency = store.fetch("pipeline_jobs", depends_on_code, "job")
        if job["status"] != "queued":
            raise StateError(
                f"job {code} is {job['status']}; dependencies change only " "while it is queued",
                code="job_not_queued",
            )
        existing = store.query_one(
            "SELECT job_code FROM job_dependencies " "WHERE job_code = ? AND depends_on_code = ?",
            (code, depends_on_code),
        )
        if existing is not None:
            raise ConflictError(
                f"job {code} already depends on {depends_on_code}",
                code="job_dependency_exists",
            )
        if _would_cycle(store, code, depends_on_code):
            raise ConflictError(
                f"job {code} depending on {depends_on_code} would close a cycle",
                code="job_dependency_cycle",
            )
        rc.insert_row(
            store,
            "job_dependencies",
            {"job_code": code, "depends_on_code": depends_on_code},
            stamp_updated=False,
        )
        store.audit(actor, "job.depend", "job", code, {"depends_on": depends_on_code})
        return {
            "job_code": code,
            "depends_on_code": depends_on_code,
            "depends_on_status": dependency["status"],
            "blockers": job_blockers(store, code),
        }


def remove_dependency(store: Store, *, actor: str, code: str, depends_on_code: str) -> Row:
    actor, code = v.require_actor_code(actor, code)
    depends_on_code = v.require_code(depends_on_code, "depends_on_code")
    with store.transaction():
        job = store.fetch("pipeline_jobs", code, "job")
        if job["status"] != "queued":
            raise StateError(
                f"job {code} is {job['status']}; dependencies change only " "while it is queued",
                code="job_not_queued",
            )
        cursor = store.conn.execute(
            "DELETE FROM job_dependencies WHERE job_code = ? AND depends_on_code = ?",
            (code, depends_on_code),
        )
        if cursor.rowcount != 1:
            raise NotFoundError(
                f"job {code} does not depend on {depends_on_code}",
                code="job_dependency_not_found",
            )
        store.audit(actor, "job.undepend", "job", code, {"depends_on": depends_on_code})
        return {
            "job_code": code,
            "depends_on_code": depends_on_code,
            "blockers": job_blockers(store, code),
        }


def list_dependencies(store: Store, code: str) -> dict[str, object]:
    """One job's prerequisites with statuses, plus its current blockers."""
    code = v.require_code(code)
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


def _closure(store: Store, root: str) -> set[str]:
    """A job plus every transitive prerequisite."""
    seen = {root}
    frontier = [root]
    while frontier:
        current = frontier.pop()
        rows = store.query(
            "SELECT depends_on_code FROM job_dependencies WHERE job_code = ?",
            (current,),
        )
        for row in rows:
            code = str(row["depends_on_code"])
            if code not in seen:
                seen.add(code)
                frontier.append(code)
    return seen


def dependency_graph(
    store: Store, *, root_code: str | None = None, limit: int = 500
) -> dict[str, object]:
    """Nodes, edges, roots, leaves, and blocked jobs for the job graph."""
    limit = v.require_int(limit, "limit", minimum=1, maximum=MAX_GRAPH_NODES)
    keep: set[str] | None = None
    if root_code is not None:
        root_code = v.require_code(root_code, "root_code")
        store.fetch("pipeline_jobs", root_code, "job")
        keep = _closure(store, root_code)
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
    store: Store,
    *,
    as_of: str | None = None,
    older_than_minutes: int = 30,
    limit: int = 100,
) -> dict[str, object]:
    """Running jobs with no heartbeat inside the threshold window."""
    moment = v.parse_datetime(as_of, "as_of") if as_of else v.utc_now().replace(microsecond=0)
    older_than_minutes = v.require_int(
        older_than_minutes, "older_than_minutes", minimum=1, maximum=100_000
    )
    limit = v.require_int(limit, "limit", minimum=1, maximum=500)
    cutoff = v.format_datetime(moment - dt.timedelta(minutes=older_than_minutes))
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
            (moment - v.parse_datetime(last_seen, "last_seen_at")).total_seconds()
        )
        jobs.append(enriched)
    return {
        "as_of": v.format_datetime(moment),
        "older_than_minutes": older_than_minutes,
        "stale": jobs,
        "stale_count": len(jobs),
    }
