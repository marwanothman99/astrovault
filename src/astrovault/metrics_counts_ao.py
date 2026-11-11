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

What the headline counts are for
-------------------------------
Metrics answer the glanceable questions: how many systems are
operational, how many sessions are open right now, how many
propagation minutes have accumulated, whether any avoidance window
is active. They deliberately do not answer performance questions --
mean Strehl belongs to sessions and summaries, where its window is
stated -- because a headline mean without a window invites
comparisons between unlike nights. Counts by status use the same
vocabulary as the registry, so a dashboard label and a list filter
never need translation.

Active avoidance is a headline, not a detail
-------------------------------------------
The count of currently active avoidance windows sits in the
headline metrics because it changes what operators may do next:
a nonzero count means propagation attempts will be refused, and
seeing it in the summary explains refusals before they happen.
Likewise open sessions and completed propagation minutes are
operational state, while performance quality stays in the session
and summary views where its window is explicit.

Counts join the summary under one key
------------------------------------
All adaptive-optics counts live under a single "ao" section of the
metrics summary and a matching Prometheus family, so a dashboard
panel and an alert rule reference the same names the CLI prints.
Scattering the counts among general sections would force every
consumer to know which section each count landed in, for no gain.

Prometheus names mirror the summary keys
---------------------------------------
The Prometheus exposition uses the same section and count names as
the JSON summary, prefixed by the registry namespace, so a graph
built from either source is recognisable in the other. One naming
scheme, two renderings, no translation table to maintain.

Session counts distinguish open from total
------------------------------------------
Total sessions measure history; open sessions measure tonight.
Both are reported, because a growing total with a stuck open count
is exactly the signature of sessions nobody remembered to close.

Performance rows are counted, not averaged, in metrics
------------------------------------------------------
The row count shows recording is happening; the quality of what
was recorded belongs to aggregates with stated windows.

Budget counts distinguish active from superseded
-------------------------------------------------
Only active budgets are headline state; superseded ones are
history and stay in list views.

Shutter events are counted as history volume
-------------------------------------------
The count shows the log is being kept; current state lives on the
guide-star detail view.

Avoidance activity is headline state
-----------------------------------
A nonzero count explains propagation refusals in advance.

Counts, not quality, in metrics
-------------------------------
Quality aggregates state their windows elsewhere.

One section, one naming scheme
------------------------------
JSON summary and Prometheus exposition share their names.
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
