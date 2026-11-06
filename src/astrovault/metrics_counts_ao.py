"""Headline adaptive-optics counts for metrics and health.

AO systems and guide stars are counted by status and kind because
an offline laser is lost correction and a maintenance system is
tonight's constraint; performance rows and sessions whole, since
their totals are what aggregates derive from; shutter events and
avoidance windows by state, because an open shutter and an active
avoidance window are the two numbers a safety glance needs;
propagations by status plus completed minutes, the accumulated
exposure total; budgets by status. One set-based statement, every
count present at zero, so a dashboard series never appears or
disappears as hardware moves through its lifecycle.

Reading the AO section
----------------------
The counts answer three glanceable questions. Is the correction
whole: operational systems and guide stars against maintenance and
offline. Is the laser safe: active avoidance windows, planned and
approved propagations awaiting their gate, completed minutes
accumulated. Is the record growing: performance rows, sessions,
and active budgets. Like every headline section these are counts
and only counts; Strehl means, closure fractions, and budget
comparisons belong to the reports that state their definitions.
"""

from __future__ import annotations

from astrovault.metrics_counts_ops import counts_row
from astrovault.store import Store


def ao_counts(store: Store) -> dict[str, int]:
    """Systems, guide stars, performance, sessions, laser safety counts."""
    return counts_row(
        store,
        "SELECT "
        "(SELECT COUNT(*) FROM ao_systems) AS ao_systems, "
        "(SELECT COUNT(*) FROM ao_systems WHERE status = 'operational') "
        "AS operational_ao_systems, "
        "(SELECT COUNT(*) FROM ao_systems WHERE status = 'maintenance') "
        "AS maintenance_ao_systems, "
        "(SELECT COUNT(*) FROM ao_systems WHERE status = 'offline') "
        "AS offline_ao_systems, "
        "(SELECT COUNT(*) FROM ao_performance) AS ao_performance_rows, "
        "(SELECT COUNT(*) FROM guide_stars) AS guide_stars, "
        "(SELECT COUNT(*) FROM guide_stars WHERE kind = 'natural') "
        "AS natural_guide_stars, "
        "(SELECT COUNT(*) FROM guide_stars WHERE kind = 'laser') AS laser_guide_stars, "
        "(SELECT COUNT(*) FROM guide_stars WHERE status = 'operational') "
        "AS operational_guide_stars, "
        "(SELECT COUNT(*) FROM laser_shutters) AS laser_shutter_events, "
        "(SELECT COUNT(*) FROM aircraft_avoidance_windows) AS avoidance_windows, "
        "(SELECT COUNT(*) FROM aircraft_avoidance_windows WHERE status = 'active') "
        "AS active_avoidance_windows, "
        "(SELECT COUNT(*) FROM laser_propagations) AS laser_propagations, "
        "(SELECT COUNT(*) FROM laser_propagations WHERE status = 'planned') "
        "AS planned_laser_propagations, "
        "(SELECT COUNT(*) FROM laser_propagations WHERE status = 'approved') "
        "AS approved_laser_propagations, "
        "(SELECT COUNT(*) FROM laser_propagations WHERE status = 'completed') "
        "AS completed_laser_propagations, "
        "(SELECT COALESCE(SUM(minutes), 0) FROM laser_propagations "
        "WHERE status = 'completed') AS laser_propagation_minutes, "
        "(SELECT COUNT(*) FROM ao_sessions) AS ao_sessions, "
        "(SELECT COUNT(*) FROM ao_sessions WHERE status = 'open') AS open_ao_sessions, "
        "(SELECT COUNT(*) FROM ao_error_budgets) AS ao_error_budgets, "
        "(SELECT COUNT(*) FROM ao_error_budgets WHERE status = 'active') "
        "AS active_ao_error_budgets",
    )
