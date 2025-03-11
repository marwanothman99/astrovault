"""Archive reporting: search, embargo counts, and integrity verification.

Search is one set-based query over products joined to their exposure (for
the target filter). The embargo report counts public vs embargoed vs
withdrawn products and bytes as of a date. Verification reconciles what
the database claims against itself — files are references only, so there
are no bytes to re-hash; instead it checks checksum format, size and
status consistency, lineage integrity (missing parents, cycles), product
provenance agreement, copy-ledger consistency (every archived product
holds a primary copy at its location, snapshots agree with the product
row, no copies outlive archival), and per-location capacity accounting
against archived primary bytes plus non-primary copy bytes. Any
problem makes ``ok`` false and the CLI exits 1 with the full report still printed.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault.declarations_registry import (
    PRODUCT_STATUSES,
    PRODUCT_TYPES,
)
from astrovault.reports_archive import embargo_counts
from astrovault.store import Row, Store
from astrovault.validation_dates import (
    parse_date,
    parse_range,
)
from astrovault.validation_text import (
    optional_choice,
    optional_codes,
)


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
    target_code, run_code, location_code = optional_codes(
        target_code=target_code,
        run_code=run_code,
        location_code=location_code,
    )
    product_type = optional_choice(product_type, PRODUCT_TYPES, "product_type")
    status = optional_choice(status, PRODUCT_STATUSES, "status")
    span = parse_range(from_date, to_date)
    return rc.paged_rows(
        store,
        select="p.*, e.target_code AS target_code",
        from_sql="FROM data_products p LEFT JOIN exposures e ON e.id = p.exposure_id",
        equals={
            "e.target_code": target_code,
            "p.run_code": run_code,
            "p.product_type": product_type,
            "p.status": status,
            "p.archive_location_code": location_code,
        },
        where=(
            "(:from_ts IS NULL OR p.created_at >= :from_ts) "
            "AND (:to_ts IS NULL OR p.created_at < :to_ts)"
        ),
        params={"from_ts": span.from_ts, "to_ts": span.to_ts_exclusive},
        order_by="p.created_at, p.code",
        page=(limit, offset),
    )


def embargo_report(store: Store, *, on_date: str) -> dict[str, object]:
    """Public vs embargoed vs withdrawn counts and bytes as of a date."""
    return {
        "on_date": parse_date(on_date, "on_date").isoformat(),
        **embargo_counts(store, on_date=on_date),
    }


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
    copy_problems = store.query(
        "SELECT 'copy_missing_primary' AS kind, p.code AS subject, "
        "'archived product has no primary copy' AS detail FROM data_products p "
        "WHERE p.status = 'archived' AND NOT EXISTS (SELECT 1 FROM product_copies c "
        "WHERE c.product_code = p.code AND c.copy_role = 'primary') "
        "UNION ALL "
        "SELECT 'copy_location_mismatch', c.product_code, "
        "'primary copy at ' || c.archive_location_code || ' but product archived at ' "
        "|| COALESCE(p.archive_location_code, 'nowhere') "
        "FROM product_copies c JOIN data_products p ON p.code = c.product_code "
        "WHERE c.copy_role = 'primary' "
        "AND c.archive_location_code IS NOT p.archive_location_code "
        "UNION ALL "
        "SELECT 'copy_snapshot_mismatch', c.product_code, "
        "'copy at ' || c.archive_location_code || ' snapshots ' || c.size_bytes "
        "|| ' bytes but the product records ' || p.size_bytes "
        "FROM product_copies c JOIN data_products p ON p.code = c.product_code "
        "WHERE c.size_bytes != p.size_bytes OR c.checksum_sha256 != p.checksum_sha256 "
        "UNION ALL "
        "SELECT 'copy_not_archived', c.product_code, "
        "'copy at ' || c.archive_location_code || ' for a ' || p.status || ' product' "
        "FROM product_copies c JOIN data_products p ON p.code = c.product_code "
        "WHERE p.status != 'archived' "
        "ORDER BY kind, subject"
    )
    for row in copy_problems:
        flag(str(row["kind"]), str(row["subject"]), str(row["detail"]))
    locations = store.query(
        "SELECT l.code, l.capacity_bytes, l.used_bytes, "
        "COALESCE(SUM(CASE WHEN p.status = 'archived' THEN p.size_bytes ELSE 0 END), 0) "
        "AS archived_bytes, "
        "SUM(CASE WHEN p.status = 'archived' THEN 1 ELSE 0 END) AS archived_count, "
        "(SELECT COALESCE(SUM(size_bytes), 0) FROM product_copies c "
        "WHERE c.archive_location_code = l.code AND c.copy_role != 'primary') "
        "AS copy_bytes, "
        "(SELECT COUNT(*) FROM product_copies c "
        "WHERE c.archive_location_code = l.code) AS copy_count "
        "FROM archive_locations l "
        "LEFT JOIN data_products p ON p.archive_location_code = l.code "
        "GROUP BY l.code, l.capacity_bytes, l.used_bytes ORDER BY l.code"
    )
    reconciliation: list[dict[str, object]] = []
    for row in locations:
        used = int(row["used_bytes"])
        archived_bytes = int(row["archived_bytes"])
        copy_bytes = int(row["copy_bytes"])
        capacity = int(row["capacity_bytes"])
        reconciled = used == archived_bytes + copy_bytes and used <= capacity
        reconciliation.append(
            {
                "location_code": row["code"],
                "capacity_bytes": capacity,
                "used_bytes": used,
                "archived_bytes": archived_bytes,
                "copy_bytes": copy_bytes,
                "copy_count": int(row["copy_count"]),
                "archived_count": int(row["archived_count"] or 0),
                "reconciled": reconciled,
            }
        )
        if not reconciled:
            flag(
                "capacity_accounting",
                str(row["code"]),
                f"used_bytes {used} != archived {archived_bytes} + copy {copy_bytes} "
                f"(capacity {capacity})",
            )
    counts = store.query_one(
        "SELECT (SELECT COUNT(*) FROM data_products) AS products, "
        "(SELECT COUNT(*) FROM calibration_frames) AS frames, "
        "(SELECT COUNT(*) FROM archive_locations) AS locations, "
        "(SELECT COUNT(*) FROM product_copies) AS copies"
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
            "product_copies": int(counts["copies"]) if counts else 0,
        },
    }
