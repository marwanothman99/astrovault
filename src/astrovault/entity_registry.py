"""The single declared entity-count registry behind health and metrics.

Every table is declared exactly once: either in :data:`COUNT_SQL`
(health label to its literal count query) -- with a second entry
in :data:`STATUS_SQL` (metrics label to its literal by-status
query) for status-bearing entities -- or in :data:`EXCLUDED_TABLES`
with the reason its count is not an operator-facing quantity.
Health reads the count mapping, metrics reads the by-status
mapping, and the guard tests compare the declaration against
the live schema, so the two surfaces cannot drift and a new
table counted nowhere fails the suite instead of silently
vanishing from the health page. Adding a table means adding
its entries here in the same commit as its migration.
"""

from __future__ import annotations

from astrovault.store import Store

# Health label -> literal row-count query, in health-report order.
COUNT_SQL: dict[str, str] = {
    "sites": "SELECT COUNT(*) AS n FROM sites",
    "telescopes": "SELECT COUNT(*) AS n FROM telescopes",
    "instruments": "SELECT COUNT(*) AS n FROM instruments",
    "institutions": "SELECT COUNT(*) AS n FROM institutions",
    "investigators": "SELECT COUNT(*) AS n FROM investigators",
    "cycles": "SELECT COUNT(*) AS n FROM observing_cycles",
    "proposals": "SELECT COUNT(*) AS n FROM proposals",
    "allocations": "SELECT COUNT(*) AS n FROM allocations",
    "targets": "SELECT COUNT(*) AS n FROM targets",
    "runs": "SELECT COUNT(*) AS n FROM observing_runs",
    "calibration_plans": "SELECT COUNT(*) AS n FROM calibration_plans",
    "calibration_frames": "SELECT COUNT(*) AS n FROM calibration_frames",
    "exposures": "SELECT COUNT(*) AS n FROM exposures",
    "products": "SELECT COUNT(*) AS n FROM data_products",
    "archive_locations": "SELECT COUNT(*) AS n FROM archive_locations",
    "maintenance_windows": "SELECT COUNT(*) AS n FROM maintenance_windows",
    "safety_interlocks": "SELECT COUNT(*) AS n FROM safety_interlocks",
    "incidents": "SELECT COUNT(*) AS n FROM incidents",
    "visitor_programs": "SELECT COUNT(*) AS n FROM visitor_programs",
    "bookings": "SELECT COUNT(*) AS n FROM bookings",
    "invoices": "SELECT COUNT(*) AS n FROM invoices",
    "actors": "SELECT COUNT(*) AS n FROM actors",
    "staff_members": "SELECT COUNT(*) AS n FROM staff_members",
    "shifts": "SELECT COUNT(*) AS n FROM shifts",
    "swap_requests": "SELECT COUNT(*) AS n FROM swap_requests",
    "handovers": "SELECT COUNT(*) AS n FROM handovers",
    "instrument_configs": "SELECT COUNT(*) AS n FROM instrument_configs",
    "pipeline_jobs": "SELECT COUNT(*) AS n FROM pipeline_jobs",
    "notifications": "SELECT COUNT(*) AS n FROM notifications",
    "panels": "SELECT COUNT(*) AS n FROM tac_panels",
    "research_programs": "SELECT COUNT(*) AS n FROM research_programs",
    "review_assignments": "SELECT COUNT(*) AS n FROM review_assignments",
    "panel_recommendations": "SELECT COUNT(*) AS n FROM panel_recommendations",
    "data_rights_extensions": "SELECT COUNT(*) AS n FROM data_rights_extensions",
    "telemetry_channels": "SELECT COUNT(*) AS n FROM telemetry_channels",
    "alerts": "SELECT COUNT(*) AS n FROM alerts",
    "pointing_models": "SELECT COUNT(*) AS n FROM pointing_models",
    "detector_characterisations": "SELECT COUNT(*) AS n FROM detector_characterisations",
    "survey_fields": "SELECT COUNT(*) AS n FROM survey_fields",
    "survey_programs": "SELECT COUNT(*) AS n FROM survey_programs",
    "transient_events": "SELECT COUNT(*) AS n FROM transient_events",
    "followup_requests": "SELECT COUNT(*) AS n FROM followup_requests",
    "funding_sources": "SELECT COUNT(*) AS n FROM funding_sources",
    "grants": "SELECT COUNT(*) AS n FROM grants",
    "expenditures": "SELECT COUNT(*) AS n FROM expenditures",
    "partner_agreements": "SELECT COUNT(*) AS n FROM partner_agreements",
    "inkind_contributions": "SELECT COUNT(*) AS n FROM inkind_contributions",
    "grant_milestones": "SELECT COUNT(*) AS n FROM grant_milestones",
    "data_releases": "SELECT COUNT(*) AS n FROM data_releases",
    "classification_projects": "SELECT COUNT(*) AS n FROM classification_projects",
    "classification_subjects": "SELECT COUNT(*) AS n FROM classification_subjects",
    "preservation_policies": "SELECT COUNT(*) AS n FROM preservation_policies",
    "fixity_audits": "SELECT COUNT(*) AS n FROM fixity_audits",
    "media_migrations": "SELECT COUNT(*) AS n FROM media_migrations",
    "enclosures": "SELECT COUNT(*) AS n FROM enclosures",
    "power_systems": "SELECT COUNT(*) AS n FROM power_systems",
    "outages": "SELECT COUNT(*) AS n FROM outage_events",
    "cooling_systems": "SELECT COUNT(*) AS n FROM cooling_systems",
    "network_links": "SELECT COUNT(*) AS n FROM network_links",
    "mirrors": "SELECT COUNT(*) AS n FROM mirrors",
    "publications": "SELECT COUNT(*) AS n FROM publications",
    "reviews": "SELECT COUNT(*) AS n FROM reviews",
    "environmental_readings": "SELECT COUNT(*) AS n FROM environmental_readings",
    "credit_accounts": "SELECT COUNT(*) AS n FROM credit_accounts",
    "credit_transactions": "SELECT COUNT(*) AS n FROM credit_transactions",
    "invoice_lines": "SELECT COUNT(*) AS n FROM invoice_lines",
    "invoice_payments": "SELECT COUNT(*) AS n FROM invoice_payments",
    "staff_certifications": "SELECT COUNT(*) AS n FROM staff_certifications",
    "handover_items": "SELECT COUNT(*) AS n FROM handover_items",
    "night_log_entries": "SELECT COUNT(*) AS n FROM night_log_entries",
    "job_dependencies": "SELECT COUNT(*) AS n FROM job_dependencies",
    "suppressed_emails": "SELECT COUNT(*) AS n FROM suppressed_emails",
    "panel_members": "SELECT COUNT(*) AS n FROM panel_members",
    "member_conflicts": "SELECT COUNT(*) AS n FROM member_conflicts",
    "telemetry_readings": "SELECT COUNT(*) AS n FROM telemetry_readings",
    "pointing_observations": "SELECT COUNT(*) AS n FROM pointing_observations",
    "focus_records": "SELECT COUNT(*) AS n FROM focus_records",
    "survey_visits": "SELECT COUNT(*) AS n FROM survey_visits",
    "grant_budget_lines": "SELECT COUNT(*) AS n FROM grant_budget_lines",
    "release_items": "SELECT COUNT(*) AS n FROM release_items",
    "classification_options": "SELECT COUNT(*) AS n FROM classification_options",
    "classifications": "SELECT COUNT(*) AS n FROM classifications",
    "product_copies": "SELECT COUNT(*) AS n FROM product_copies",
    "enclosure_events": "SELECT COUNT(*) AS n FROM enclosure_events",
    "power_readings": "SELECT COUNT(*) AS n FROM power_readings",
    "outage_affected_systems": "SELECT COUNT(*) AS n FROM outage_affected_systems",
    "cooling_readings": "SELECT COUNT(*) AS n FROM cooling_readings",
    "link_checks": "SELECT COUNT(*) AS n FROM link_checks",
    "mirror_events": "SELECT COUNT(*) AS n FROM mirror_events",
    "mirror_cleanings": "SELECT COUNT(*) AS n FROM mirror_cleanings",
    "image_quality_readings": "SELECT COUNT(*) AS n FROM image_quality_readings",
    "throughput_measurements": "SELECT COUNT(*) AS n FROM throughput_measurements",
    "citation_snapshots": "SELECT COUNT(*) AS n FROM citation_snapshots",
    "publication_authors": "SELECT COUNT(*) AS n FROM publication_authors",
    "publication_proposals": "SELECT COUNT(*) AS n FROM publication_proposals",
    "publication_products": "SELECT COUNT(*) AS n FROM publication_products",
    "publication_releases": "SELECT COUNT(*) AS n FROM publication_releases",
    "publication_grants": "SELECT COUNT(*) AS n FROM publication_grants",
    "error_events": "SELECT COUNT(*) AS n FROM error_events",
    "saved_queries": "SELECT COUNT(*) AS n FROM saved_queries",
    "planet_candidates": "SELECT COUNT(*) AS n FROM planet_candidates",
    "ephemeris_versions": "SELECT COUNT(*) AS n FROM ephemeris_versions",
    "transit_observations": "SELECT COUNT(*) AS n FROM transit_observations",
    "rv_observations": "SELECT COUNT(*) AS n FROM rv_observations",
    "arc_lamps": "SELECT COUNT(*) AS n FROM arc_lamps",
    "lamp_usage_log": "SELECT COUNT(*) AS n FROM lamp_usage_log",
    "lamp_lines": "SELECT COUNT(*) AS n FROM lamp_lines",
    "wavelength_solutions": "SELECT COUNT(*) AS n FROM wavelength_solutions",
    "wave_solution_matches": "SELECT COUNT(*) AS n FROM wave_solution_matches",
    "spectral_features": "SELECT COUNT(*) AS n FROM spectral_features",
    "photometry_points": "SELECT COUNT(*) AS n FROM photometry_points",
    "comp_stars": "SELECT COUNT(*) AS n FROM comp_stars",
    "standard_stars": "SELECT COUNT(*) AS n FROM standard_stars",
    "standard_star_magnitudes": "SELECT COUNT(*) AS n FROM standard_star_magnitudes",
    "eclipse_events": "SELECT COUNT(*) AS n FROM eclipse_events",
    "astrometric_solutions": "SELECT COUNT(*) AS n FROM astrometric_solutions",
    "position_measurements": "SELECT COUNT(*) AS n FROM position_measurements",
    "minor_planets": "SELECT COUNT(*) AS n FROM minor_planets",
    "occultation_events": "SELECT COUNT(*) AS n FROM occultation_events",
    "occultation_reports": "SELECT COUNT(*) AS n FROM occultation_reports",
    "alert_streams": "SELECT COUNT(*) AS n FROM alert_streams",
    "alert_packets": "SELECT COUNT(*) AS n FROM alert_packets",
    "microlensing_events": "SELECT COUNT(*) AS n FROM microlensing_events",
    "microlensing_observations": "SELECT COUNT(*) AS n FROM microlensing_observations",
    "antennas": "SELECT COUNT(*) AS n FROM antennas",
    "antenna_arrays": "SELECT COUNT(*) AS n FROM antenna_arrays",
    "array_antennas": "SELECT COUNT(*) AS n FROM array_antennas",
    "radio_observations": "SELECT COUNT(*) AS n FROM radio_observations",
    "rfi_events": "SELECT COUNT(*) AS n FROM rfi_events",
    "ao_systems": "SELECT COUNT(*) AS n FROM ao_systems",
    "ao_performance": "SELECT COUNT(*) AS n FROM ao_performance",
    "guide_stars": "SELECT COUNT(*) AS n FROM guide_stars",
    "laser_shutters": "SELECT COUNT(*) AS n FROM laser_shutters",
    "aircraft_avoidance_windows": "SELECT COUNT(*) AS n FROM aircraft_avoidance_windows",
    "laser_propagations": "SELECT COUNT(*) AS n FROM laser_propagations",
    "ao_sessions": "SELECT COUNT(*) AS n FROM ao_sessions",
    "ao_error_budgets": "SELECT COUNT(*) AS n FROM ao_error_budgets",
    "gw_events": "SELECT COUNT(*) AS n FROM gw_events",
    "skymap_tiles": "SELECT COUNT(*) AS n FROM skymap_tiles",
    "counterpart_candidates": "SELECT COUNT(*) AS n FROM counterpart_candidates",
    "gw_campaigns": "SELECT COUNT(*) AS n FROM gw_campaigns",
    "gw_campaign_telescopes": "SELECT COUNT(*) AS n FROM gw_campaign_telescopes",
    "gw_campaign_observations": "SELECT COUNT(*) AS n FROM gw_campaign_observations",
}

# Metrics label -> literal by-status query, status-bearing entities only.
STATUS_SQL: dict[str, str] = {
    "site": "SELECT status, COUNT(*) AS n FROM sites GROUP BY status",
    "telescope": "SELECT status, COUNT(*) AS n FROM telescopes GROUP BY status",
    "instrument": "SELECT status, COUNT(*) AS n FROM instruments GROUP BY status",
    "institution": "SELECT status, COUNT(*) AS n FROM institutions GROUP BY status",
    "investigator": "SELECT status, COUNT(*) AS n FROM investigators GROUP BY status",
    "cycle": "SELECT status, COUNT(*) AS n FROM observing_cycles GROUP BY status",
    "proposal": "SELECT status, COUNT(*) AS n FROM proposals GROUP BY status",
    "allocation": "SELECT status, COUNT(*) AS n FROM allocations GROUP BY status",
    "target": "SELECT status, COUNT(*) AS n FROM targets GROUP BY status",
    "run": "SELECT status, COUNT(*) AS n FROM observing_runs GROUP BY status",
    "calibration_plan": "SELECT status, COUNT(*) AS n FROM calibration_plans GROUP BY status",
    "calibration_frame": "SELECT status, COUNT(*) AS n FROM calibration_frames GROUP BY status",
    "exposure": "SELECT status, COUNT(*) AS n FROM exposures GROUP BY status",
    "product": "SELECT status, COUNT(*) AS n FROM data_products GROUP BY status",
    "archive_location": "SELECT status, COUNT(*) AS n FROM archive_locations GROUP BY status",
    "maintenance_window": "SELECT status, COUNT(*) AS n FROM maintenance_windows GROUP BY status",
    "safety_interlock": "SELECT status, COUNT(*) AS n FROM safety_interlocks GROUP BY status",
    "incident": "SELECT status, COUNT(*) AS n FROM incidents GROUP BY status",
    "visitor_program": "SELECT status, COUNT(*) AS n FROM visitor_programs GROUP BY status",
    "booking": "SELECT status, COUNT(*) AS n FROM bookings GROUP BY status",
    "invoice": "SELECT status, COUNT(*) AS n FROM invoices GROUP BY status",
    "actor": "SELECT status, COUNT(*) AS n FROM actors GROUP BY status",
    "staff_member": "SELECT status, COUNT(*) AS n FROM staff_members GROUP BY status",
    "shift": "SELECT status, COUNT(*) AS n FROM shifts GROUP BY status",
    "swap_request": "SELECT status, COUNT(*) AS n FROM swap_requests GROUP BY status",
    "handover": "SELECT status, COUNT(*) AS n FROM handovers GROUP BY status",
    "instrument_config": "SELECT status, COUNT(*) AS n FROM instrument_configs GROUP BY status",
    "pipeline_job": "SELECT status, COUNT(*) AS n FROM pipeline_jobs GROUP BY status",
    "notification": "SELECT status, COUNT(*) AS n FROM notifications GROUP BY status",
    "panel": "SELECT status, COUNT(*) AS n FROM tac_panels GROUP BY status",
    "research_program": "SELECT status, COUNT(*) AS n FROM research_programs GROUP BY status",
    "review_assignment": "SELECT status, COUNT(*) AS n FROM review_assignments GROUP BY status",
    "panel_recommendation": (
        "SELECT status, COUNT(*) AS n FROM panel_recommendations GROUP BY " "status"
    ),
    "data_rights_extension": (
        "SELECT status, COUNT(*) AS n FROM data_rights_extensions GROUP BY " "status"
    ),
    "telemetry_channel": "SELECT status, COUNT(*) AS n FROM telemetry_channels GROUP BY status",
    "alert": "SELECT status, COUNT(*) AS n FROM alerts GROUP BY status",
    "pointing_model": "SELECT status, COUNT(*) AS n FROM pointing_models GROUP BY status",
    "detector_characterisation": (
        "SELECT status, COUNT(*) AS n FROM detector_characterisations GROUP BY " "status"
    ),
    "survey_field": "SELECT status, COUNT(*) AS n FROM survey_fields GROUP BY status",
    "survey_program": "SELECT status, COUNT(*) AS n FROM survey_programs GROUP BY status",
    "transient_event": "SELECT status, COUNT(*) AS n FROM transient_events GROUP BY status",
    "followup_request": "SELECT status, COUNT(*) AS n FROM followup_requests GROUP BY status",
    "funding_source": "SELECT status, COUNT(*) AS n FROM funding_sources GROUP BY status",
    "grant": "SELECT status, COUNT(*) AS n FROM grants GROUP BY status",
    "expenditure": "SELECT status, COUNT(*) AS n FROM expenditures GROUP BY status",
    "partner_agreement": "SELECT status, COUNT(*) AS n FROM partner_agreements GROUP BY status",
    "inkind_contribution": "SELECT status, COUNT(*) AS n FROM inkind_contributions GROUP BY status",
    "grant_milestone": "SELECT status, COUNT(*) AS n FROM grant_milestones GROUP BY status",
    "data_release": "SELECT status, COUNT(*) AS n FROM data_releases GROUP BY status",
    "classification_project": (
        "SELECT status, COUNT(*) AS n FROM classification_projects GROUP BY " "status"
    ),
    "classification_subject": (
        "SELECT status, COUNT(*) AS n FROM classification_subjects GROUP BY " "status"
    ),
    "preservation_policy": (
        "SELECT status, COUNT(*) AS n FROM preservation_policies GROUP BY " "status"
    ),
    "fixity_audit": "SELECT status, COUNT(*) AS n FROM fixity_audits GROUP BY status",
    "media_migration": "SELECT status, COUNT(*) AS n FROM media_migrations GROUP BY status",
    "enclosure": "SELECT status, COUNT(*) AS n FROM enclosures GROUP BY status",
    "power_system": "SELECT status, COUNT(*) AS n FROM power_systems GROUP BY status",
    "outage": "SELECT status, COUNT(*) AS n FROM outage_events GROUP BY status",
    "cooling_system": "SELECT status, COUNT(*) AS n FROM cooling_systems GROUP BY status",
    "network_link": "SELECT status, COUNT(*) AS n FROM network_links GROUP BY status",
    "mirror": "SELECT status, COUNT(*) AS n FROM mirrors GROUP BY status",
    "publication": "SELECT status, COUNT(*) AS n FROM publications GROUP BY status",
    "planet_candidate": "SELECT status, COUNT(*) AS n FROM planet_candidates GROUP BY status",
    "arc_lamp": "SELECT status, COUNT(*) AS n FROM arc_lamps GROUP BY status",
    "wavelength_solution": "SELECT status, COUNT(*) AS n FROM wavelength_solutions GROUP BY status",
    "standard_star": "SELECT status, COUNT(*) AS n FROM standard_stars GROUP BY status",
    "astrometric_solution": (
        "SELECT status, COUNT(*) AS n FROM astrometric_solutions GROUP BY " "status"
    ),
    "minor_planet": "SELECT status, COUNT(*) AS n FROM minor_planets GROUP BY status",
    "occultation_event": ("SELECT status, COUNT(*) AS n FROM occultation_events GROUP BY status"),
    "alert_stream": "SELECT status, COUNT(*) AS n FROM alert_streams GROUP BY status",
    "alert_packet": "SELECT status, COUNT(*) AS n FROM alert_packets GROUP BY status",
    "microlensing_event": ("SELECT status, COUNT(*) AS n FROM microlensing_events GROUP BY status"),
    "antenna": "SELECT status, COUNT(*) AS n FROM antennas GROUP BY status",
    "antenna_array": "SELECT status, COUNT(*) AS n FROM antenna_arrays GROUP BY status",
    "radio_observation": ("SELECT status, COUNT(*) AS n FROM radio_observations GROUP BY status"),
    "rfi_event": "SELECT status, COUNT(*) AS n FROM rfi_events GROUP BY status",
    "ao_system": "SELECT status, COUNT(*) AS n FROM ao_systems GROUP BY status",
    "guide_star": "SELECT status, COUNT(*) AS n FROM guide_stars GROUP BY status",
    "aircraft_avoidance_window": (
        "SELECT status, COUNT(*) AS n FROM aircraft_avoidance_windows GROUP BY status"
    ),
    "laser_propagation": "SELECT status, COUNT(*) AS n FROM laser_propagations GROUP BY status",
    "ao_session": "SELECT status, COUNT(*) AS n FROM ao_sessions GROUP BY status",
    "ao_error_budget": "SELECT status, COUNT(*) AS n FROM ao_error_budgets GROUP BY status",
    "gw_event": "SELECT status, COUNT(*) AS n FROM gw_events GROUP BY status",
    "skymap_tile": "SELECT status, COUNT(*) AS n FROM skymap_tiles GROUP BY status",
    "counterpart_candidate": (
        "SELECT status, COUNT(*) AS n FROM counterpart_candidates GROUP BY status"
    ),
    "gw_campaign": "SELECT status, COUNT(*) AS n FROM gw_campaigns GROUP BY status",
}

# Tables deliberately not health-counted, each with its reason. A
# table joins this mapping only when its count is reported
# elsewhere or is not an operator-facing quantity at all.
EXCLUDED_TABLES: dict[str, str] = {
    "asset_maintenance_config": "per-asset configuration rows, counted through their assets",
    "audit_log": "append-only ledger, reported as audit_entries in metrics totals",
    "proposal_co_investigators": "link rows, counted through proposals and investigators",
    "run_targets": "link rows, counted through observing runs and targets",
    "schema_migrations": "internal version ledger, reported as schema_version",
    "site_conditions": "per-site threshold configuration, counted through sites",
    "site_staffing_requirements": "per-site staffing configuration, counted through sites",
}


def health_counts(store: Store) -> dict[str, int]:
    """Row count per health label, one literal query per entry."""
    return {
        label: int(row["n"]) if (row := store.query_one(sql)) is not None else 0
        for label, sql in COUNT_SQL.items()
    }


def status_counts(store: Store) -> dict[str, dict[str, int]]:
    """Counts by status per metrics label, status-bearing entries only."""
    return {
        label: {str(row["status"]): int(row["n"]) for row in store.query(sql)}
        for label, sql in STATUS_SQL.items()
    }
