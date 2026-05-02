"""Entity-count registry data, core segment: registry and operations.

The first segment of the single declared registry assembled in
``entity_registry``; see that module for the contract. Entries
are in health-report order.
"""

from __future__ import annotations

from typing import NamedTuple


class EntityCount(NamedTuple):
    """One counted table: health label, table, literal queries.

    ``status_label``/``status_sql`` are set only for
    status-bearing entities metrics counts by status.
    """

    health_label: str
    table: str
    count_sql: str
    status_label: str | None = None
    status_sql: str | None = None


CORE_ENTITY_COUNTS: tuple[EntityCount, ...] = (
    EntityCount(
        "sites",
        "sites",
        "SELECT COUNT(*) AS n FROM sites",
        "site",
        "SELECT status, COUNT(*) AS n FROM sites GROUP BY status",
    ),
    EntityCount(
        "telescopes",
        "telescopes",
        "SELECT COUNT(*) AS n FROM telescopes",
        "telescope",
        "SELECT status, COUNT(*) AS n FROM telescopes GROUP BY status",
    ),
    EntityCount(
        "instruments",
        "instruments",
        "SELECT COUNT(*) AS n FROM instruments",
        "instrument",
        "SELECT status, COUNT(*) AS n FROM instruments GROUP BY status",
    ),
    EntityCount(
        "institutions",
        "institutions",
        "SELECT COUNT(*) AS n FROM institutions",
        "institution",
        "SELECT status, COUNT(*) AS n FROM institutions GROUP BY status",
    ),
    EntityCount(
        "investigators",
        "investigators",
        "SELECT COUNT(*) AS n FROM investigators",
        "investigator",
        "SELECT status, COUNT(*) AS n FROM investigators GROUP BY status",
    ),
    EntityCount(
        "cycles",
        "observing_cycles",
        "SELECT COUNT(*) AS n FROM observing_cycles",
        "cycle",
        "SELECT status, COUNT(*) AS n FROM observing_cycles GROUP BY status",
    ),
    EntityCount(
        "proposals",
        "proposals",
        "SELECT COUNT(*) AS n FROM proposals",
        "proposal",
        "SELECT status, COUNT(*) AS n FROM proposals GROUP BY status",
    ),
    EntityCount(
        "allocations",
        "allocations",
        "SELECT COUNT(*) AS n FROM allocations",
        "allocation",
        "SELECT status, COUNT(*) AS n FROM allocations GROUP BY status",
    ),
    EntityCount(
        "targets",
        "targets",
        "SELECT COUNT(*) AS n FROM targets",
        "target",
        "SELECT status, COUNT(*) AS n FROM targets GROUP BY status",
    ),
    EntityCount(
        "runs",
        "observing_runs",
        "SELECT COUNT(*) AS n FROM observing_runs",
        "run",
        "SELECT status, COUNT(*) AS n FROM observing_runs GROUP BY status",
    ),
    EntityCount(
        "calibration_plans",
        "calibration_plans",
        "SELECT COUNT(*) AS n FROM calibration_plans",
        "calibration_plan",
        "SELECT status, COUNT(*) AS n FROM calibration_plans GROUP BY status",
    ),
    EntityCount(
        "calibration_frames",
        "calibration_frames",
        "SELECT COUNT(*) AS n FROM calibration_frames",
        "calibration_frame",
        "SELECT status, COUNT(*) AS n FROM calibration_frames GROUP BY status",
    ),
    EntityCount(
        "exposures",
        "exposures",
        "SELECT COUNT(*) AS n FROM exposures",
        "exposure",
        "SELECT status, COUNT(*) AS n FROM exposures GROUP BY status",
    ),
    EntityCount(
        "products",
        "data_products",
        "SELECT COUNT(*) AS n FROM data_products",
        "product",
        "SELECT status, COUNT(*) AS n FROM data_products GROUP BY status",
    ),
    EntityCount(
        "archive_locations",
        "archive_locations",
        "SELECT COUNT(*) AS n FROM archive_locations",
        "archive_location",
        "SELECT status, COUNT(*) AS n FROM archive_locations GROUP BY status",
    ),
    EntityCount(
        "maintenance_windows",
        "maintenance_windows",
        "SELECT COUNT(*) AS n FROM maintenance_windows",
        "maintenance_window",
        "SELECT status, COUNT(*) AS n FROM maintenance_windows GROUP BY status",
    ),
    EntityCount(
        "safety_interlocks",
        "safety_interlocks",
        "SELECT COUNT(*) AS n FROM safety_interlocks",
        "safety_interlock",
        "SELECT status, COUNT(*) AS n FROM safety_interlocks GROUP BY status",
    ),
    EntityCount(
        "incidents",
        "incidents",
        "SELECT COUNT(*) AS n FROM incidents",
        "incident",
        "SELECT status, COUNT(*) AS n FROM incidents GROUP BY status",
    ),
    EntityCount(
        "visitor_programs",
        "visitor_programs",
        "SELECT COUNT(*) AS n FROM visitor_programs",
        "visitor_program",
        "SELECT status, COUNT(*) AS n FROM visitor_programs GROUP BY status",
    ),
    EntityCount(
        "bookings",
        "bookings",
        "SELECT COUNT(*) AS n FROM bookings",
        "booking",
        "SELECT status, COUNT(*) AS n FROM bookings GROUP BY status",
    ),
    EntityCount(
        "invoices",
        "invoices",
        "SELECT COUNT(*) AS n FROM invoices",
        "invoice",
        "SELECT status, COUNT(*) AS n FROM invoices GROUP BY status",
    ),
    EntityCount(
        "actors",
        "actors",
        "SELECT COUNT(*) AS n FROM actors",
        "actor",
        "SELECT status, COUNT(*) AS n FROM actors GROUP BY status",
    ),
    EntityCount(
        "staff_members",
        "staff_members",
        "SELECT COUNT(*) AS n FROM staff_members",
        "staff_member",
        "SELECT status, COUNT(*) AS n FROM staff_members GROUP BY status",
    ),
    EntityCount(
        "shifts",
        "shifts",
        "SELECT COUNT(*) AS n FROM shifts",
        "shift",
        "SELECT status, COUNT(*) AS n FROM shifts GROUP BY status",
    ),
    EntityCount(
        "swap_requests",
        "swap_requests",
        "SELECT COUNT(*) AS n FROM swap_requests",
        "swap_request",
        "SELECT status, COUNT(*) AS n FROM swap_requests GROUP BY status",
    ),
    EntityCount(
        "handovers",
        "handovers",
        "SELECT COUNT(*) AS n FROM handovers",
        "handover",
        "SELECT status, COUNT(*) AS n FROM handovers GROUP BY status",
    ),
    EntityCount(
        "instrument_configs",
        "instrument_configs",
        "SELECT COUNT(*) AS n FROM instrument_configs",
        "instrument_config",
        "SELECT status, COUNT(*) AS n FROM instrument_configs GROUP BY status",
    ),
    EntityCount(
        "pipeline_jobs",
        "pipeline_jobs",
        "SELECT COUNT(*) AS n FROM pipeline_jobs",
        "pipeline_job",
        "SELECT status, COUNT(*) AS n FROM pipeline_jobs GROUP BY status",
    ),
    EntityCount(
        "notifications",
        "notifications",
        "SELECT COUNT(*) AS n FROM notifications",
        "notification",
        "SELECT status, COUNT(*) AS n FROM notifications GROUP BY status",
    ),
    EntityCount(
        "panels",
        "tac_panels",
        "SELECT COUNT(*) AS n FROM tac_panels",
        "panel",
        "SELECT status, COUNT(*) AS n FROM tac_panels GROUP BY status",
    ),
    EntityCount(
        "research_programs",
        "research_programs",
        "SELECT COUNT(*) AS n FROM research_programs",
        "research_program",
        "SELECT status, COUNT(*) AS n FROM research_programs GROUP BY status",
    ),
    EntityCount(
        "review_assignments",
        "review_assignments",
        "SELECT COUNT(*) AS n FROM review_assignments",
        "review_assignment",
        "SELECT status, COUNT(*) AS n FROM review_assignments GROUP BY status",
    ),
    EntityCount(
        "panel_recommendations",
        "panel_recommendations",
        "SELECT COUNT(*) AS n FROM panel_recommendations",
        "panel_recommendation",
        "SELECT status, COUNT(*) AS n FROM panel_recommendations GROUP BY status",
    ),
    EntityCount(
        "data_rights_extensions",
        "data_rights_extensions",
        "SELECT COUNT(*) AS n FROM data_rights_extensions",
        "data_rights_extension",
        "SELECT status, COUNT(*) AS n FROM data_rights_extensions GROUP BY status",
    ),
    EntityCount(
        "telemetry_channels",
        "telemetry_channels",
        "SELECT COUNT(*) AS n FROM telemetry_channels",
        "telemetry_channel",
        "SELECT status, COUNT(*) AS n FROM telemetry_channels GROUP BY status",
    ),
    EntityCount(
        "alerts",
        "alerts",
        "SELECT COUNT(*) AS n FROM alerts",
        "alert",
        "SELECT status, COUNT(*) AS n FROM alerts GROUP BY status",
    ),
)
