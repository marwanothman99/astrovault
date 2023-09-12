"""Archive reporting: search, embargo counts, and integrity verification.

Search is one set-based query over products joined to their exposure (for
the target filter). The embargo report counts public vs embargoed vs
withdrawn products and bytes as of a date. Verification reconciles what
the database claims against itself — files are references only, so there
are no bytes to re-hash; instead it checks checksum format, size and
status consistency, lineage integrity (missing parents, cycles), product
provenance agreement, and per-location capacity accounting against the
sum of archived product sizes. Any problem makes ``ok`` false and the CLI
exits 1 with the full report still printed.
"""

from __future__ import annotations

from datetime import timedelta

from astrovault import validation as v
from astrovault.declarations import PRODUCT_STATUSES, PRODUCT_TYPES
from astrovault.errors import ValidationError
from astrovault.registry_common import page_bounds
from astrovault.store import Row, Store


def archive_search(
    store: Store,
    *,
    target_code: str | None = None,
    run_code: str | None = None,
    product_type: str | None = None,
    status: str | None = None,
    location_code: str | None = None,
    from_date: str | None = None,
    to_date: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    """Paged product search; the date range bounds product creation date."""
    if target_code is not None:
        target_code = v.require_code(target_code, "target_code")
    if run_code is not None:
        run_code = v.require_code(run_code, "run_code")
    if location_code is not None:
        location_code = v.require_code(location_code, "location_code")
    if product_type is not None:
        product_type = v.require_choice(product_type, PRODUCT_TYPES, "product_type")
    if status is not None:
        status = v.require_choice(status, PRODUCT_STATUSES, "status")
    start = v.parse_date(from_date, "from_date") if from_date else None
    end = v.parse_date(to_date, "to_date") if to_date else None
    if start is not None and end is not None and end < start:
        raise ValidationError(
            f"to_date {end.isoformat()} is before from_date {start.isoformat()}",
            code="invalid_date_range",
        )
    limit, offset = page_bounds(limit, offset)
    where = (
        "WHERE (:target IS NULL OR e.target_code = :target) "
        "AND (:run IS NULL OR p.run_code = :run) "
        "AND (:type IS NULL OR p.product_type = :type) "
        "AND (:status IS NULL OR p.status = :status) "
        "AND (:location IS NULL OR p.archive_location_code = :location) "
        "AND (:from_ts IS NULL OR p.created_at >= :from_ts) "
        "AND (:to_ts IS NULL OR p.created_at < :to_ts)"
    )
    params: dict[str, object] = {
        "target": target_code,
        "run": run_code,
        "type": product_type,
        "status": status,
        "location": location_code,
        "from_ts": f"{start.isoformat()}T00:00:00Z" if start else None,
        "to_ts": f"{(end + timedelta(days=1)).isoformat()}T00:00:00Z" if end else None,
    }
    join = "FROM data_products p LEFT JOIN exposures e ON e.id = p.exposure_id"
    count = store.conn.execute(
        f"SELECT COUNT(*) AS n {join} {where}",
        params,
    ).fetchone()
    rows = [
        dict(row)
        for row in store.conn.execute(
            f"SELECT p.*, e.target_code AS target_code {join} {where} "
            "ORDER BY p.created_at, p.code LIMIT :limit OFFSET :offset",
            {**params, "limit": limit, "offset": offset},
        ).fetchall()
    ]
    return rows, int(count["n"])


def embargo_report(store: Store, *, on_date: str) -> dict[str, object]:
    """Public vs embargoed vs withdrawn counts and bytes as of a date."""
    on = v.parse_date(on_date, "on_date").isoformat()
    row = store.query_one(
        "SELECT "
        "SUM(CASE WHEN status = 'withdrawn' THEN 1 ELSE 0 END) AS withdrawn_count, "
        "SUM(CASE WHEN status != 'withdrawn' AND (proprietary_until IS NULL "
        "OR proprietary_until < ?) THEN 1 ELSE 0 END) AS public_count, "
        "SUM(CASE WHEN status != 'withdrawn' AND proprietary_until >= ? "
        "THEN 1 ELSE 0 END) AS embargoed_count, "
        "COALESCE(SUM(CASE WHEN status != 'withdrawn' AND (proprietary_until IS NULL "
        "OR proprietary_until < ?) THEN size_bytes ELSE 0 END), 0) AS public_bytes, "
        "COALESCE(SUM(CASE WHEN status != 'withdrawn' AND proprietary_until >= ? "
        "THEN size_bytes ELSE 0 END), 0) AS embargoed_bytes, "
        "COUNT(*) AS total_count FROM data_products",
        (on, on, on, on),
    )
    report: dict[str, object] = {"on_date": on}
    for key in (
        "public_count",
        "embargoed_count",
        "withdrawn_count",
        "public_bytes",
        "embargoed_bytes",
        "total_count",
    ):
        report[key] = int(row[key]) if row and row[key] is not None else 0
    return report


def _lineage_cycles(parents: dict[str, str | None]) -> list[str]:
    """Product codes that sit on a derived_from cycle (iterative DFS)."""
    state: dict[str, int] = {}  # 0 unvisited, 1 in stack, 2 done
    cyclic: list[str] = []
    for start in parents:
        if state.get(start, 0) != 0:
            continue
        path: list[str] = []
        current: str | None = start
        while current is not None and state.get(current, 0) == 0:
            state[current] = 1
            path.append(current)
            current = parents.get(current)
        if current is not None and state.get(current) == 1 and current in path:
            cyclic.extend(path[path.index(current) :])
        for code in path:
            state[code] = 2
    return sorted(set(cyclic))


def archive_verify(store: Store) -> dict[str, object]:
    """Reconcile checksums, lineage, provenance, and capacity accounting."""
    problems: list[dict[str, object]] = []

    def flag(kind: str, subject: str, detail: str) -> None:
        problems.append({"kind": kind, "subject": subject, "detail": detail})

    bad_checksums = store.query(
        "SELECT code FROM data_products WHERE length(checksum_sha256) != 64 "
        "OR checksum_sha256 GLOB '*[^0-9a-f]*' ORDER BY code"
    )
    for row in bad_checksums:
        flag("checksum_format", str(row["code"]), "product checksum is not lowercase sha256")
    bad_frames = store.query(
        "SELECT id FROM calibration_frames WHERE length(checksum_sha256) != 64 "
        "OR checksum_sha256 GLOB '*[^0-9a-f]*' ORDER BY id"
    )
    for row in bad_frames:
        flag("checksum_format", f"frame:{row['id']}", "frame checksum is not lowercase sha256")
    inconsistent = store.query(
        "SELECT code, status FROM data_products WHERE size_bytes < 0 "
        "OR (status = 'archived' AND (archive_location_code IS NULL OR archived_at IS NULL)) "
        "OR (status IN ('produced', 'validated') AND archive_location_code IS NOT NULL) "
        "ORDER BY code"
    )
    for row in inconsistent:
        flag("status_consistency", str(row["code"]), f"status {row['status']} is inconsistent")
    provenance = store.query(
        "SELECT p.code FROM data_products p JOIN exposures e ON e.id = p.exposure_id "
        "WHERE p.run_code IS NOT NULL AND p.run_code != e.run_code ORDER BY p.code"
    )
    for row in provenance:
        flag("provenance_mismatch", str(row["code"]), "product run disagrees with exposure run")
    parents = {
        str(row["code"]): (str(row["derived_from_code"]) if row["derived_from_code"] else None)
        for row in store.query("SELECT code, derived_from_code FROM data_products")
    }
    for code, parent in sorted(parents.items()):
        if parent is not None and parent not in parents:
            flag("lineage_missing_parent", code, f"parent {parent} does not exist")
    for code in _lineage_cycles(parents):
        flag("lineage_cycle", code, "product sits on a derived_from cycle")
    locations = store.query(
        "SELECT l.code, l.capacity_bytes, l.used_bytes, "
        "COALESCE(SUM(CASE WHEN p.status = 'archived' THEN p.size_bytes ELSE 0 END), 0) "
        "AS archived_bytes, "
        "SUM(CASE WHEN p.status = 'archived' THEN 1 ELSE 0 END) AS archived_count "
        "FROM archive_locations l "
        "LEFT JOIN data_products p ON p.archive_location_code = l.code "
        "GROUP BY l.code, l.capacity_bytes, l.used_bytes ORDER BY l.code"
    )
    reconciliation: list[dict[str, object]] = []
    for row in locations:
        used = int(row["used_bytes"])
        archived_bytes = int(row["archived_bytes"])
        capacity = int(row["capacity_bytes"])
        reconciled = used == archived_bytes and used <= capacity
        reconciliation.append(
            {
                "location_code": row["code"],
                "capacity_bytes": capacity,
                "used_bytes": used,
                "archived_bytes": archived_bytes,
                "archived_count": int(row["archived_count"] or 0),
                "reconciled": reconciled,
            }
        )
        if not reconciled:
            flag(
                "capacity_accounting",
                str(row["code"]),
                f"used_bytes {used} != archived sum {archived_bytes} (capacity {capacity})",
            )
    counts = store.query_one(
        "SELECT (SELECT COUNT(*) FROM data_products) AS products, "
        "(SELECT COUNT(*) FROM calibration_frames) AS frames, "
        "(SELECT COUNT(*) FROM archive_locations) AS locations"
    )
    return {
        "ok": not problems,
        "problem_count": len(problems),
        "problems": problems,
        "reconciliation": reconciliation,
        "checked": {
            "products": int(counts["products"]) if counts else 0,
            "calibration_frames": int(counts["frames"]) if counts else 0,
            "archive_locations": int(counts["locations"]) if counts else 0,
        },
    }
