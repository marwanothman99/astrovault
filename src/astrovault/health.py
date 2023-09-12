"""Health reporting that actually verifies the database.

``health`` runs SQLite's own ``integrity_check`` and ``foreign_key_check``,
confirms the applied schema version is the latest this build knows, and
reports the journal mode. Any failed check makes the status ``degraded``
and the CLI exits 1, so a container probe or monitoring scrape sees the
failure instead of a cheerful ``ok`` over a corrupt file.
"""

from __future__ import annotations

from astrovault import __version__
from astrovault.schema import LATEST_VERSION
from astrovault.store import Store

_COUNT_TABLES = (
    ("sites", "sites"),
    ("telescopes", "telescopes"),
    ("instruments", "instruments"),
    ("investigators", "investigators"),
    ("institutions", "institutions"),
    ("cycles", "observing_cycles"),
    ("proposals", "proposals"),
    ("reviews", "reviews"),
    ("allocations", "allocations"),
    ("targets", "targets"),
    ("runs", "observing_runs"),
    ("calibration_plans", "calibration_plans"),
    ("calibration_frames", "calibration_frames"),
    ("exposures", "exposures"),
    ("products", "data_products"),
    ("archive_locations", "archive_locations"),
)


def health(store: Store) -> dict[str, object]:
    conn = store.conn
    integrity_rows = [str(row[0]) for row in conn.execute("PRAGMA integrity_check")]
    integrity_ok = integrity_rows == ["ok"]
    fk_violations = len(conn.execute("PRAGMA foreign_key_check").fetchall())
    journal_mode = str(conn.execute("PRAGMA journal_mode").fetchone()[0]).lower()
    schema_version = store.schema_version()
    journal_ok = journal_mode in ("wal", "memory")  # :memory: cannot be WAL
    checks: dict[str, object] = {
        "integrity_check": "ok" if integrity_ok else integrity_rows,
        "foreign_key_violations": fk_violations,
        "schema_current": schema_version == LATEST_VERSION,
        "journal_mode": journal_mode,
        "journal_mode_ok": journal_ok,
    }
    degraded = (
        not integrity_ok or fk_violations > 0 or schema_version != LATEST_VERSION or not journal_ok
    )
    counts_sql = ", ".join(
        f"(SELECT COUNT(*) FROM {table}) AS {label}"  # noqa: S608 - static names
        for label, table in _COUNT_TABLES
    )
    counts = store.query_one(f"SELECT {counts_sql}")
    return {
        "status": "degraded" if degraded else "ok",
        "version": __version__,
        "schema_version": schema_version,
        "latest_schema_version": LATEST_VERSION,
        "checks": checks,
        "counts": counts or {},
    }
