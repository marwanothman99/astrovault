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
    counts = store.query_one(
        "SELECT "
        "(SELECT COUNT(*) FROM sites) AS sites, "
        "(SELECT COUNT(*) FROM telescopes) AS telescopes, "
        "(SELECT COUNT(*) FROM instruments) AS instruments, "
        "(SELECT COUNT(*) FROM institutions) AS institutions, "
        "(SELECT COUNT(*) FROM investigators) AS investigators, "
        "(SELECT COUNT(*) FROM observing_cycles) AS cycles, "
        "(SELECT COUNT(*) FROM proposals) AS proposals, "
        "(SELECT COUNT(*) FROM allocations) AS allocations, "
        "(SELECT COUNT(*) FROM targets) AS targets, "
        "(SELECT COUNT(*) FROM observing_runs) AS runs, "
        "(SELECT COUNT(*) FROM calibration_plans) AS calibration_plans, "
        "(SELECT COUNT(*) FROM calibration_frames) AS calibration_frames, "
        "(SELECT COUNT(*) FROM exposures) AS exposures, "
        "(SELECT COUNT(*) FROM data_products) AS products, "
        "(SELECT COUNT(*) FROM archive_locations) AS archive_locations, "
        "(SELECT COUNT(*) FROM maintenance_windows) AS maintenance_windows, "
        "(SELECT COUNT(*) FROM safety_interlocks) AS safety_interlocks, "
        "(SELECT COUNT(*) FROM incidents) AS incidents, "
        "(SELECT COUNT(*) FROM visitor_programs) AS visitor_programs, "
        "(SELECT COUNT(*) FROM bookings) AS bookings, "
        "(SELECT COUNT(*) FROM invoices) AS invoices, "
        "(SELECT COUNT(*) FROM actors) AS actors, "
        "(SELECT COUNT(*) FROM staff_members) AS staff_members, "
        "(SELECT COUNT(*) FROM shifts) AS shifts, "
        "(SELECT COUNT(*) FROM swap_requests) AS swap_requests, "
        "(SELECT COUNT(*) FROM handovers) AS handovers, "
        "(SELECT COUNT(*) FROM instrument_configs) AS instrument_configs, "
        "(SELECT COUNT(*) FROM pipeline_jobs) AS pipeline_jobs, "
        "(SELECT COUNT(*) FROM notifications) AS notifications, "
        "(SELECT COUNT(*) FROM tac_panels) AS panels, "
        "(SELECT COUNT(*) FROM research_programs) AS research_programs, "
        "(SELECT COUNT(*) FROM review_assignments) AS review_assignments, "
        "(SELECT COUNT(*) FROM panel_recommendations) AS panel_recommendations, "
        "(SELECT COUNT(*) FROM data_rights_extensions) AS data_rights_extensions, "
        "(SELECT COUNT(*) FROM telemetry_channels) AS telemetry_channels, "
        "(SELECT COUNT(*) FROM alerts) AS alerts, "
        "(SELECT COUNT(*) FROM pointing_models) AS pointing_models, "
        "(SELECT COUNT(*) FROM detector_characterisations) AS detector_characterisations, "
        "(SELECT COUNT(*) FROM survey_fields) AS survey_fields, "
        "(SELECT COUNT(*) FROM survey_programs) AS survey_programs, "
        "(SELECT COUNT(*) FROM transient_events) AS transient_events, "
        "(SELECT COUNT(*) FROM followup_requests) AS followup_requests, "
        "(SELECT COUNT(*) FROM funding_sources) AS funding_sources, "
        "(SELECT COUNT(*) FROM grants) AS grants, "
        "(SELECT COUNT(*) FROM expenditures) AS expenditures, "
        "(SELECT COUNT(*) FROM partner_agreements) AS partner_agreements, "
        "(SELECT COUNT(*) FROM inkind_contributions) AS inkind_contributions, "
        "(SELECT COUNT(*) FROM grant_milestones) AS grant_milestones, "
        "(SELECT COUNT(*) FROM data_releases) AS data_releases, "
        "(SELECT COUNT(*) FROM classification_projects) AS classification_projects, "
        "(SELECT COUNT(*) FROM classification_subjects) AS classification_subjects, "
        "(SELECT COUNT(*) FROM preservation_policies) AS preservation_policies, "
        "(SELECT COUNT(*) FROM fixity_audits) AS fixity_audits, "
        "(SELECT COUNT(*) FROM media_migrations) AS media_migrations, "
        "(SELECT COUNT(*) FROM enclosures) AS enclosures, "
        "(SELECT COUNT(*) FROM power_systems) AS power_systems, "
        "(SELECT COUNT(*) FROM outage_events) AS outages, "
        "(SELECT COUNT(*) FROM cooling_systems) AS cooling_systems, "
        "(SELECT COUNT(*) FROM network_links) AS network_links, "
        "(SELECT COUNT(*) FROM mirrors) AS mirrors, "
        "(SELECT COUNT(*) FROM publications) AS publications, "
        "(SELECT COUNT(*) FROM reviews) AS reviews, "
        "(SELECT COUNT(*) FROM environmental_readings) AS environmental_readings, "
        "(SELECT COUNT(*) FROM credit_accounts) AS credit_accounts, "
        "(SELECT COUNT(*) FROM credit_transactions) AS credit_transactions, "
        "(SELECT COUNT(*) FROM invoice_lines) AS invoice_lines, "
        "(SELECT COUNT(*) FROM invoice_payments) AS invoice_payments, "
        "(SELECT COUNT(*) FROM staff_certifications) AS staff_certifications, "
        "(SELECT COUNT(*) FROM handover_items) AS handover_items, "
        "(SELECT COUNT(*) FROM night_log_entries) AS night_log_entries, "
        "(SELECT COUNT(*) FROM job_dependencies) AS job_dependencies, "
        "(SELECT COUNT(*) FROM suppressed_emails) AS suppressed_emails, "
        "(SELECT COUNT(*) FROM panel_members) AS panel_members, "
        "(SELECT COUNT(*) FROM member_conflicts) AS member_conflicts, "
        "(SELECT COUNT(*) FROM telemetry_readings) AS telemetry_readings, "
        "(SELECT COUNT(*) FROM pointing_observations) AS pointing_observations, "
        "(SELECT COUNT(*) FROM focus_records) AS focus_records, "
        "(SELECT COUNT(*) FROM survey_visits) AS survey_visits, "
        "(SELECT COUNT(*) FROM grant_budget_lines) AS grant_budget_lines, "
        "(SELECT COUNT(*) FROM release_items) AS release_items, "
        "(SELECT COUNT(*) FROM classification_options) AS classification_options, "
        "(SELECT COUNT(*) FROM classifications) AS classifications, "
        "(SELECT COUNT(*) FROM product_copies) AS product_copies, "
        "(SELECT COUNT(*) FROM enclosure_events) AS enclosure_events, "
        "(SELECT COUNT(*) FROM power_readings) AS power_readings, "
        "(SELECT COUNT(*) FROM outage_affected_systems) AS outage_affected_systems, "
        "(SELECT COUNT(*) FROM cooling_readings) AS cooling_readings, "
        "(SELECT COUNT(*) FROM link_checks) AS link_checks, "
        "(SELECT COUNT(*) FROM mirror_events) AS mirror_events, "
        "(SELECT COUNT(*) FROM mirror_cleanings) AS mirror_cleanings, "
        "(SELECT COUNT(*) FROM image_quality_readings) AS image_quality_readings, "
        "(SELECT COUNT(*) FROM throughput_measurements) AS throughput_measurements, "
        "(SELECT COUNT(*) FROM citation_snapshots) AS citation_snapshots, "
        "(SELECT COUNT(*) FROM publication_authors) AS publication_authors, "
        "(SELECT COUNT(*) FROM publication_proposals) AS publication_proposals, "
        "(SELECT COUNT(*) FROM publication_products) AS publication_products, "
        "(SELECT COUNT(*) FROM publication_releases) AS publication_releases, "
        "(SELECT COUNT(*) FROM publication_grants) AS publication_grants, "
        "(SELECT COUNT(*) FROM error_events) AS error_events, "
        "(SELECT COUNT(*) FROM saved_queries) AS saved_queries, "
        "(SELECT COUNT(*) FROM planet_candidates) AS planet_candidates, "
        "(SELECT COUNT(*) FROM ephemeris_versions) AS ephemeris_versions, "
        "(SELECT COUNT(*) FROM transit_observations) AS transit_observations, "
        "(SELECT COUNT(*) FROM rv_observations) AS rv_observations, "
        "(SELECT COUNT(*) FROM arc_lamps) AS arc_lamps, "
        "(SELECT COUNT(*) FROM lamp_usage_log) AS lamp_usage_log, "
        "(SELECT COUNT(*) FROM lamp_lines) AS lamp_lines, "
        "(SELECT COUNT(*) FROM wavelength_solutions) AS wavelength_solutions, "
        "(SELECT COUNT(*) FROM wave_solution_matches) AS wave_solution_matches, "
        "(SELECT COUNT(*) FROM spectral_features) AS spectral_features, "
        "(SELECT COUNT(*) FROM photometry_points) AS photometry_points, "
        "(SELECT COUNT(*) FROM comp_stars) AS comp_stars, "
        "(SELECT COUNT(*) FROM standard_stars) AS standard_stars, "
        "(SELECT COUNT(*) FROM standard_star_magnitudes) AS standard_star_magnitudes, "
        "(SELECT COUNT(*) FROM eclipse_events) AS eclipse_events, "
        "(SELECT COUNT(*) FROM astrometric_solutions) AS astrometric_solutions, "
        "(SELECT COUNT(*) FROM position_measurements) AS position_measurements"
    )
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
