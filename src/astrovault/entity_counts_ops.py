"""Entity-count registry data, operations segment.

The middle segment of the single declared registry assembled
in ``entity_registry``; see that module for the contract.
"""

from __future__ import annotations

from astrovault.entity_counts_core import EntityCount

OPS_ENTITY_COUNTS: tuple[EntityCount, ...] = (
    EntityCount(
        "pointing_models",
        "pointing_models",
        "SELECT COUNT(*) AS n FROM pointing_models",
        "pointing_model",
        "SELECT status, COUNT(*) AS n FROM pointing_models GROUP BY status",
    ),
    EntityCount(
        "detector_characterisations",
        "detector_characterisations",
        "SELECT COUNT(*) AS n FROM detector_characterisations",
        "detector_characterisation",
        "SELECT status, COUNT(*) AS n FROM detector_characterisations GROUP BY status",
    ),
    EntityCount(
        "survey_fields",
        "survey_fields",
        "SELECT COUNT(*) AS n FROM survey_fields",
        "survey_field",
        "SELECT status, COUNT(*) AS n FROM survey_fields GROUP BY status",
    ),
    EntityCount(
        "survey_programs",
        "survey_programs",
        "SELECT COUNT(*) AS n FROM survey_programs",
        "survey_program",
        "SELECT status, COUNT(*) AS n FROM survey_programs GROUP BY status",
    ),
    EntityCount(
        "transient_events",
        "transient_events",
        "SELECT COUNT(*) AS n FROM transient_events",
        "transient_event",
        "SELECT status, COUNT(*) AS n FROM transient_events GROUP BY status",
    ),
    EntityCount(
        "followup_requests",
        "followup_requests",
        "SELECT COUNT(*) AS n FROM followup_requests",
        "followup_request",
        "SELECT status, COUNT(*) AS n FROM followup_requests GROUP BY status",
    ),
    EntityCount(
        "funding_sources",
        "funding_sources",
        "SELECT COUNT(*) AS n FROM funding_sources",
        "funding_source",
        "SELECT status, COUNT(*) AS n FROM funding_sources GROUP BY status",
    ),
    EntityCount(
        "grants",
        "grants",
        "SELECT COUNT(*) AS n FROM grants",
        "grant",
        "SELECT status, COUNT(*) AS n FROM grants GROUP BY status",
    ),
    EntityCount(
        "expenditures",
        "expenditures",
        "SELECT COUNT(*) AS n FROM expenditures",
        "expenditure",
        "SELECT status, COUNT(*) AS n FROM expenditures GROUP BY status",
    ),
    EntityCount(
        "partner_agreements",
        "partner_agreements",
        "SELECT COUNT(*) AS n FROM partner_agreements",
        "partner_agreement",
        "SELECT status, COUNT(*) AS n FROM partner_agreements GROUP BY status",
    ),
    EntityCount(
        "inkind_contributions",
        "inkind_contributions",
        "SELECT COUNT(*) AS n FROM inkind_contributions",
        "inkind_contribution",
        "SELECT status, COUNT(*) AS n FROM inkind_contributions GROUP BY status",
    ),
    EntityCount(
        "grant_milestones",
        "grant_milestones",
        "SELECT COUNT(*) AS n FROM grant_milestones",
        "grant_milestone",
        "SELECT status, COUNT(*) AS n FROM grant_milestones GROUP BY status",
    ),
    EntityCount(
        "data_releases",
        "data_releases",
        "SELECT COUNT(*) AS n FROM data_releases",
        "data_release",
        "SELECT status, COUNT(*) AS n FROM data_releases GROUP BY status",
    ),
    EntityCount(
        "classification_projects",
        "classification_projects",
        "SELECT COUNT(*) AS n FROM classification_projects",
        "classification_project",
        "SELECT status, COUNT(*) AS n FROM classification_projects GROUP BY status",
    ),
    EntityCount(
        "classification_subjects",
        "classification_subjects",
        "SELECT COUNT(*) AS n FROM classification_subjects",
        "classification_subject",
        "SELECT status, COUNT(*) AS n FROM classification_subjects GROUP BY status",
    ),
    EntityCount(
        "preservation_policies",
        "preservation_policies",
        "SELECT COUNT(*) AS n FROM preservation_policies",
        "preservation_policy",
        "SELECT status, COUNT(*) AS n FROM preservation_policies GROUP BY status",
    ),
    EntityCount(
        "fixity_audits",
        "fixity_audits",
        "SELECT COUNT(*) AS n FROM fixity_audits",
        "fixity_audit",
        "SELECT status, COUNT(*) AS n FROM fixity_audits GROUP BY status",
    ),
    EntityCount(
        "media_migrations",
        "media_migrations",
        "SELECT COUNT(*) AS n FROM media_migrations",
        "media_migration",
        "SELECT status, COUNT(*) AS n FROM media_migrations GROUP BY status",
    ),
    EntityCount(
        "enclosures",
        "enclosures",
        "SELECT COUNT(*) AS n FROM enclosures",
        "enclosure",
        "SELECT status, COUNT(*) AS n FROM enclosures GROUP BY status",
    ),
    EntityCount(
        "power_systems",
        "power_systems",
        "SELECT COUNT(*) AS n FROM power_systems",
        "power_system",
        "SELECT status, COUNT(*) AS n FROM power_systems GROUP BY status",
    ),
    EntityCount(
        "outages",
        "outage_events",
        "SELECT COUNT(*) AS n FROM outage_events",
        "outage",
        "SELECT status, COUNT(*) AS n FROM outage_events GROUP BY status",
    ),
    EntityCount(
        "cooling_systems",
        "cooling_systems",
        "SELECT COUNT(*) AS n FROM cooling_systems",
        "cooling_system",
        "SELECT status, COUNT(*) AS n FROM cooling_systems GROUP BY status",
    ),
    EntityCount(
        "network_links",
        "network_links",
        "SELECT COUNT(*) AS n FROM network_links",
        "network_link",
        "SELECT status, COUNT(*) AS n FROM network_links GROUP BY status",
    ),
    EntityCount(
        "mirrors",
        "mirrors",
        "SELECT COUNT(*) AS n FROM mirrors",
        "mirror",
        "SELECT status, COUNT(*) AS n FROM mirrors GROUP BY status",
    ),
    EntityCount(
        "publications",
        "publications",
        "SELECT COUNT(*) AS n FROM publications",
        "publication",
        "SELECT status, COUNT(*) AS n FROM publications GROUP BY status",
    ),
    EntityCount("reviews", "reviews", "SELECT COUNT(*) AS n FROM reviews"),
    EntityCount(
        "environmental_readings",
        "environmental_readings",
        "SELECT COUNT(*) AS n FROM environmental_readings",
    ),
    EntityCount("credit_accounts", "credit_accounts", "SELECT COUNT(*) AS n FROM credit_accounts"),
    EntityCount(
        "credit_transactions",
        "credit_transactions",
        "SELECT COUNT(*) AS n FROM credit_transactions",
    ),
    EntityCount("invoice_lines", "invoice_lines", "SELECT COUNT(*) AS n FROM invoice_lines"),
    EntityCount(
        "invoice_payments", "invoice_payments", "SELECT COUNT(*) AS n FROM invoice_payments"
    ),
    EntityCount(
        "staff_certifications",
        "staff_certifications",
        "SELECT COUNT(*) AS n FROM staff_certifications",
    ),
    EntityCount("handover_items", "handover_items", "SELECT COUNT(*) AS n FROM handover_items"),
    EntityCount(
        "night_log_entries", "night_log_entries", "SELECT COUNT(*) AS n FROM night_log_entries"
    ),
    EntityCount(
        "job_dependencies", "job_dependencies", "SELECT COUNT(*) AS n FROM job_dependencies"
    ),
    EntityCount(
        "suppressed_emails", "suppressed_emails", "SELECT COUNT(*) AS n FROM suppressed_emails"
    ),
    EntityCount("panel_members", "panel_members", "SELECT COUNT(*) AS n FROM panel_members"),
    EntityCount(
        "member_conflicts", "member_conflicts", "SELECT COUNT(*) AS n FROM member_conflicts"
    ),
    EntityCount(
        "telemetry_readings", "telemetry_readings", "SELECT COUNT(*) AS n FROM telemetry_readings"
    ),
    EntityCount(
        "pointing_observations",
        "pointing_observations",
        "SELECT COUNT(*) AS n FROM pointing_observations",
    ),
    EntityCount("focus_records", "focus_records", "SELECT COUNT(*) AS n FROM focus_records"),
    EntityCount("survey_visits", "survey_visits", "SELECT COUNT(*) AS n FROM survey_visits"),
)
