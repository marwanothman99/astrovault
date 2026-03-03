"""Allowlisted tables and columns for the generic registry helpers.

Split from ``registry_common`` at the data seam: these sets are the
only table and column names the generic insert, update, fetch, and
list helpers may interpolate into SQL text, and every value still
travels as a bound parameter. Keeping the allowlists in one small
module means a reviewer auditing what SQL the generic layer can
emit reads one file, and a new table joins exactly one set here
beside its migration and its literal queries.
"""

from __future__ import annotations

import re

from astrovault.schema import CODE_TABLES

MAX_PAGE_SIZE = 500


# Tables keyed by an integer id rather than a stable code.
_ID_TABLES = frozenset(
    {
        "calibration_frames",
        "exposures",
        "credit_transactions",
        "invoice_lines",
        "invoice_payments",
        "staff_certifications",
        "handover_items",
        "night_log_entries",
        "notifications",
        "member_conflicts",
        "review_assignments",
        "panel_recommendations",
        "data_rights_extensions",
        "telemetry_readings",
        "pointing_observations",
        "focus_records",
        "survey_visits",
        "grant_budget_lines",
        "classification_options",
        "classifications",
        "product_copies",
        "enclosure_events",
        "power_readings",
        "cooling_readings",
        "link_checks",
        "mirror_events",
        "mirror_cleanings",
        "image_quality_readings",
        "throughput_measurements",
        "citation_snapshots",
        "publication_authors",
        "ephemeris_versions",
        "transit_observations",
        "rv_observations",
        "lamp_usage_log",
        "lamp_lines",
        "wave_solution_matches",
        "spectral_features",
        "photometry_points",
        "comp_stars",
        "standard_star_magnitudes",
        "eclipse_events",
    }
)


_COLUMN_RE = re.compile(r"^[a-z][a-z0-9_]*$")


_INSERT_TABLES = (
    CODE_TABLES
    | _ID_TABLES
    | {
        "allocations",
        "proposal_co_investigators",
        "reviews",
        "run_targets",
        "environmental_readings",
        "site_conditions",
        "asset_maintenance_config",
        "credit_accounts",
        "site_staffing_requirements",
        "job_dependencies",
        "suppressed_emails",
        "panel_members",
        "telemetry_readings",
        "pointing_observations",
        "focus_records",
        "release_items",
        "product_copies",
        "outage_affected_systems",
        "publication_proposals",
        "publication_products",
        "publication_releases",
        "publication_grants",
    }
)


# Key column for update_row: code-keyed tables by code, id-keyed by id,
# credit accounts by their institution.
_UPDATE_KEYS = {table: "code" for table in CODE_TABLES} | {
    "allocations": "id",
    "calibration_frames": "id",
    "exposures": "id",
    "credit_accounts": "institution_code",
    "staff_certifications": "id",
    "handover_items": "id",
    "notifications": "id",
    "review_assignments": "id",
    "panel_recommendations": "id",
    "data_rights_extensions": "id",
    "telemetry_readings": "id",
    "pointing_observations": "id",
    "focus_records": "id",
    "survey_visits": "id",
    "grant_budget_lines": "id",
    "classification_options": "id",
    "classifications": "id",
    "product_copies": "id",
    "lamp_lines": "id",
    "spectral_features": "id",
    "photometry_points": "id",
    "comp_stars": "id",
    "standard_star_magnitudes": "id",
    "eclipse_events": "id",
}


# Child table -> (parent table, parent label, parent column) for
# list_child_rows; the parent must exist before its children are listed.
_CHILD_PARENTS = {
    "reviews": ("proposals", "proposal", "proposal_code"),
    "invoice_lines": ("invoices", "invoice", "invoice_code"),
    "invoice_payments": ("invoices", "invoice", "invoice_code"),
    "handover_items": ("handovers", "handover", "handover_code"),
    "panel_members": ("tac_panels", "panel", "panel_code"),
}
