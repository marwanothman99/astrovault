"""Headline photometry counts, shared by metrics and health.

Split from ``metrics_counts_science`` at the section seam when
photometry arrived: one set-based query, no table loaded into
Python. Points are counted by quality because the rejected
share is the data-quality backlog; standards by status because
only active ones anchor calibration, and a catalogue of
candidates with no active standard is a night that cannot be
calibrated, visible at a glance.

Reading the counts
------------------
The point count by quality is a data-quality instrument: a
rising rejected share after a camera change, or a suspect share
that never gets resolved, is visible here before it distorts a
light curve. The comparison-star count beside the point count
says whether differential calibration is even possible for the
targets being measured; points without declared comparisons
are raw magnitudes awaiting a calibration story. Standards are
counted by status because the active count is the one that
matters on the night: zero active standards means zero-point
and extinction reports will answer partial, and the operator
should learn that from the health surface, not from a failed
calibration at the telescope.

Why one query
-------------
All counts come from a single set-based statement of scalar
subqueries, so the metrics endpoint never loads a table into
Python and never issues a query per count. The statement is
read-only and index-friendly; on the largest table it is a
count, not a scan of rows into memory. New photometry tables
join this statement in the commit that creates them, beside
their health-table entry, so the three surfaces -- metrics,
health, Prometheus -- cannot disagree about what exists.

Health, metrics, and Prometheus read the same row
-------------------------------------------------
This section function is the single source for photometry
counts on all three observability surfaces. That singleness is
a correctness property, not tidiness: an alert threshold on a
Prometheus gauge and the health page an operator opens in
response must describe the same quantity, or the response to
the alert starts with reconciling two numbers instead of
fixing the condition. When a new photometry table arrives, its
count joins this statement, the health table list, and the
Prometheus section in one commit, and the summary tests check
all three agree.

Zero is a real count
-------------------
Every count is present even when zero, because a missing key
and a zero count mean different things to a dashboard: one is a
broken pipeline, the other is an empty catalogue. The statement
always returns its full row shape, and consumers never guess.

Counts beside calibration readiness
----------------------------------
Active standards and declared comparisons are counted beside
the points they would calibrate, so readiness is visible
before the night starts. A catalogue that cannot calibrate
tonight should be discovered at planning time, not at the
telescope.

Readiness before the night
--------------------------
Counting active standards and declared comparisons beside the
points turns this section into a pre-night checklist: if either
is zero, calibration tonight will answer partial, and the time
to fix that is before the dome opens. The counts are cheap;
the night they save is not.

Counts are integers, always present
-----------------------------------
Every key in the section row is an integer count, present at
zero, so consumers never branch on absence. The shape is the
contract; the values are the night's facts.
"""

from __future__ import annotations

from astrovault.metrics_counts_ops import counts_row
from astrovault.store import Store


def photometry_counts(store: Store) -> dict[str, int]:
    """Photometry points, comparisons, standards, and eclipses."""
    return counts_row(
        store,
        "SELECT "
        "(SELECT COUNT(*) FROM photometry_points) AS photometry_points, "
        "(SELECT COUNT(*) FROM photometry_points WHERE quality = 'good') "
        "AS good_photometry_points, "
        "(SELECT COUNT(*) FROM photometry_points WHERE quality = 'suspect') "
        "AS suspect_photometry_points, "
        "(SELECT COUNT(*) FROM photometry_points WHERE quality = 'rejected') "
        "AS rejected_photometry_points, "
        "(SELECT COUNT(DISTINCT target_code) FROM photometry_points) "
        "AS photometry_targets, "
        "(SELECT COUNT(*) FROM comp_stars) AS comp_stars, "
        "(SELECT COUNT(*) FROM standard_stars WHERE status = 'active') "
        "AS active_standard_stars, "
        "(SELECT COUNT(*) FROM standard_stars WHERE status = 'candidate') "
        "AS candidate_standard_stars, "
        "(SELECT COUNT(*) FROM standard_star_magnitudes) "
        "AS standard_star_magnitudes, "
        "(SELECT COUNT(*) FROM eclipse_events) AS eclipse_events",
    )
