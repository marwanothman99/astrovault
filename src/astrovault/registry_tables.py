"""Allowlisted tables and columns for the generic registry helpers.

The registry helpers' data seam: these sets are the
only table and column names the generic insert, update, fetch, and
list helpers may interpolate into SQL text, and every value still
travels as a bound parameter. Keeping the allowlists in one small
module means a reviewer auditing what SQL the generic layer can
emit reads one file, and a new table joins exactly one set here
beside its migration and its literal queries.

The allowlist discipline
------------------------
Generic helpers that interpolate a table or column name into SQL
text are safe only while every name they can emit was written
by a developer and reviewed. These sets are that review, made
executable: a name not in the set is refused with a typed error
before any SQL is built, so a future caller passing user input
as a table name gets a refusal, not an injection. Values are
never interpolated at all; they travel as bound parameters in
every helper, which is why the S608 suppressions in the write
layer can honestly cite these allowlists.

Joining a set
-------------
A new table joins exactly the sets its access patterns need, in
the same commit as its migration: id-keyed tables join the id
set and the update-key map, code-keyed tables are already known
through the schema's code-table registry, and child tables
declare their parent so list helpers can refuse a ghost parent.
Joining a set "just in case" is refused in review, because each
entry is a standing permission for generic code to touch that
table; the smallest set that serves the declared commands is
the correct one. The hygiene tests compare these sets against
the schema and the literal-SQL mappings, so a table added to
one place and forgotten in another fails the suite rather than
failing at runtime on a night shift.

Page size
---------
The maximum page size lives here because it is a property of
the generic list layer, not of any entity: five hundred rows is
already more than an operator reads, and an unbounded page is
how a script accidentally loads a decade of telemetry into
memory. Callers may ask for less; nobody may ask for more.

Reviewing the generic layer's reach
----------------------------------
A security review of the generic registry layer reads this
module and the column allowlists, and thereby knows every SQL
statement shape the layer can emit. That boundedness is the
design: generic code with unbounded reach would need its
callers audited instead, and callers are many. Keeping the
reach enumerable in two small data modules is what makes the
convenience of generic helpers compatible with auditing them.

Sets, not lists
---------------
The allowlists are frozensets: membership is the only
question, order is meaningless, and immutability means no
caller can widen the generic layer's reach at runtime. A list
would invite appending; a set that cannot be mutated makes the
reviewed reach the actual reach, in every process, always.

Child parents are declared here
------------------------------
Which table is a child of which parent, for list purposes, is
stated beside the allowlists rather than inferred from column
names. Inference would guess wrong exactly where naming is
irregular, and a wrong guess would refuse valid lists or admit
ghost parents; declaration makes the relationship reviewed data.

Adding a table is a checklist, enforced
--------------------------------------
Migration, allowlist entry, literal queries, metrics and
health entries, and the hygiene comparisons that tie them
together: a new table that misses a step fails the suite with
the missing piece named. The checklist is executable, which
is why it is followed.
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
        "position_measurements",
        "occultation_reports",
        "alert_packets",
        "microlensing_observations",
        "array_antennas",
        "rfi_events",
        "ao_performance",
        "laser_shutters",
        "aircraft_avoidance_windows",
        "laser_propagations",
        "gw_campaign_observations",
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
        "gw_campaign_telescopes",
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
    "position_measurements": "id",
    "occultation_reports": "id",
    "alert_packets": "id",
    "microlensing_observations": "id",
    "array_antennas": "id",
    "rfi_events": "id",
    "ao_performance": "id",
    "laser_shutters": "id",
    "aircraft_avoidance_windows": "id",
    "laser_propagations": "id",
    "gw_campaign_observations": "id",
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
