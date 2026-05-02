"""Health reporting that actually verifies the database.

``health`` runs SQLite's own ``integrity_check`` and ``foreign_key_check``,
confirms the applied schema version is the latest this build knows, and
reports the journal mode. Any failed check makes the status ``degraded``
and the CLI exits 1, so a container probe or monitoring scrape sees the
failure instead of a cheerful ``ok`` over a corrupt file.

The spectroscopy tables join the health counts for the same
reason every table does: a database that silently lost a
table to a bad restore should say so on the health page,
not at the moment an operator tries to fit a solution.
Counts are reported, never judged -- health does not declare
a site degraded for having no active wavelength solution,
because a photometry-only night is a legitimate state.  The
judgement belongs to the operator reading the numbers; the
health command's job is to guarantee the numbers are real.
"""

from __future__ import annotations

from astrovault import __version__
from astrovault.entity_registry import health_counts
from astrovault.error_events import recent_error_count
from astrovault.metrics import summary_counts
from astrovault.schema import LATEST_VERSION
from astrovault.store import Store
from astrovault.structured_log import current_config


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
    counts = health_counts(store)
    summaries = summary_counts(store)
    config = current_config()
    pipeline = summaries["pipeline"]
    engineering = summaries["engineering"]
    assert isinstance(pipeline, dict) and isinstance(engineering, dict)  # noqa: S101
    observability: dict[str, object] = {
        "error_events_last_24h": recent_error_count(store),
        "error_events_total": counts.get("error_events", 0),
        "pending_notifications": pipeline["pending_notifications"],
        "queued_jobs": pipeline["queued_jobs"],
        "open_alerts": engineering["open_alerts"],
        "logging": config.summary()
        if config is not None
        else {
            "enabled": False,
            "level": "info",
            "format": "text",
            "correlation_id": None,
            "log_file": None,
        },
    }
    return {
        "status": "degraded" if degraded else "ok",
        "version": __version__,
        "schema_version": schema_version,
        "latest_schema_version": LATEST_VERSION,
        "checks": checks,
        "counts": counts,
        # Informational only: engaged interlocks do not degrade DB health.
        **summaries,
        "observability": observability,
    }
