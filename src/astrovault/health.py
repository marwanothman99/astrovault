"""Health reporting that actually verifies the database.

``health`` runs SQLite's own ``integrity_check`` and ``foreign_key_check``,
confirms the applied schema version is the latest this build knows, and
reports the journal mode. Any failed check makes the status ``degraded``
and the CLI exits 1, so a container probe or monitoring scrape sees the
failure instead of a cheerful ``ok`` over a corrupt file.
"""

from __future__ import annotations

from astrovault import __version__
from astrovault.error_events import recent_error_count
from astrovault.metrics import ENTITIES, summary_counts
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
    count_tables = [(count, table) for _label, table, count in ENTITIES] + [
        ("reviews", "reviews"),
        ("environmental_readings", "environmental_readings"),
        ("credit_accounts", "credit_accounts"),
        ("credit_transactions", "credit_transactions"),
        ("invoice_lines", "invoice_lines"),
        ("invoice_payments", "invoice_payments"),
        ("staff_certifications", "staff_certifications"),
        ("handover_items", "handover_items"),
        ("night_log_entries", "night_log_entries"),
        ("job_dependencies", "job_dependencies"),
        ("suppressed_emails", "suppressed_emails"),
        ("panel_members", "panel_members"),
        ("member_conflicts", "member_conflicts"),
        ("telemetry_readings", "telemetry_readings"),
        ("pointing_observations", "pointing_observations"),
        ("focus_records", "focus_records"),
        ("survey_visits", "survey_visits"),
        ("grant_budget_lines", "grant_budget_lines"),
        ("release_items", "release_items"),
        ("classification_options", "classification_options"),
        ("classifications", "classifications"),
        ("product_copies", "product_copies"),
        ("enclosure_events", "enclosure_events"),
        ("power_readings", "power_readings"),
        ("outage_affected_systems", "outage_affected_systems"),
        ("cooling_readings", "cooling_readings"),
        ("link_checks", "link_checks"),
        ("mirror_events", "mirror_events"),
        ("mirror_cleanings", "mirror_cleanings"),
        ("image_quality_readings", "image_quality_readings"),
        ("throughput_measurements", "throughput_measurements"),
        ("citation_snapshots", "citation_snapshots"),
        ("publication_authors", "publication_authors"),
        ("publication_proposals", "publication_proposals"),
        ("publication_products", "publication_products"),
        ("publication_releases", "publication_releases"),
        ("publication_grants", "publication_grants"),
        ("error_events", "error_events"),
    ]
    counts_sql = ", ".join(
        f"(SELECT COUNT(*) FROM {table}) AS {label}"  # noqa: S608 - static names
        for label, table in count_tables
    )
    counts = store.query_one(f"SELECT {counts_sql}")
    summaries = summary_counts(store)
    config = current_config()
    pipeline = summaries["pipeline"]
    engineering = summaries["engineering"]
    assert isinstance(pipeline, dict) and isinstance(engineering, dict)  # noqa: S101
    observability: dict[str, object] = {
        "error_events_last_24h": recent_error_count(store),
        "error_events_total": (counts or {}).get("error_events", 0),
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
        "counts": counts or {},
        # Informational only: engaged interlocks do not degrade DB health.
        **summaries,
        "observability": observability,
    }
