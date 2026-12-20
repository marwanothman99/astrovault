"""Headline multi-messenger counts for metrics and health.

Events are counted by status because a candidate awaiting
confirmation and a retracted alert are opposite operational
states; tiles by active and superseded, because only active tiles
claim probability; candidates by status, because a confirmed
counterpart is the number the whole response exists to produce;
campaigns by status plus assigned telescopes and linked and
completed runs, the response effort actually spent. One set-based
statement, every count present at zero, so a dashboard series
never appears or disappears as an alert moves through its
lifecycle.

Reading the section
-------------------
The counts answer three glanceable questions. Is anything live:
candidate and confirmed events against retracted. Is the sky
mapped: active tiles against superseded. Is the response working:
confirmed counterparts, active campaigns, completed linked runs.
Like every headline section these are counts and only counts;
covered probability and latency belong to the campaign report,
where their definitions are stated.

One section, one naming scheme
------------------------------
All multi-messenger counts live under a single "gw" section of
the metrics summary and a matching Prometheus family, so a
dashboard panel and an alert rule reference the same names the
CLI prints.
Alerts in the headline counts
-----------------------------
Gravitational-wave counts belong in the headline summary
because an unconfirmed candidate event with no campaign is an
operational debt the whole network should see at a glance, the
same way an active laser avoidance window is. The counts are
deliberately shallow -- statuses and totals, no covered
probability, no latency -- because headline metrics are read by
dashboards that poll, and the definitions that need care live
in the campaign coverage report where they are stated once.
A dashboard that wants response quality reads that report; a
dashboard that wants to know whether anything is waiting reads
these counts.

Zero is a stated count
----------------------
Every count in the section is present at zero on an empty
registry, including statuses no event has reached yet. A
dashboard series that appears only when the first retracted
alert arrives cannot be alerted on before that day, and a
missing key reads as a broken exporter rather than a quiet
sky. Stating the zeroes costs one set-based statement and
buys a stable schema for every consumer downstream.

"""

from __future__ import annotations

from astrovault.metrics_counts_ops import counts_row
from astrovault.store import Store


def gw_counts(store: Store) -> dict[str, int]:
    """Events, tiles, candidates, and campaign counts by status."""
    return counts_row(
        store,
        "SELECT "
        "(SELECT COUNT(*) FROM gw_events) AS gw_events, "
        "(SELECT COUNT(*) FROM gw_events WHERE status = 'candidate') "
        "AS candidate_gw_events, "
        "(SELECT COUNT(*) FROM gw_events WHERE status = 'confirmed') "
        "AS confirmed_gw_events, "
        "(SELECT COUNT(*) FROM gw_events WHERE status = 'retracted') "
        "AS retracted_gw_events, "
        "(SELECT COUNT(*) FROM skymap_tiles) AS skymap_tiles, "
        "(SELECT COUNT(*) FROM skymap_tiles WHERE status = 'active') "
        "AS active_skymap_tiles, "
        "(SELECT COALESCE(SUM(probability_bps), 0) FROM skymap_tiles "
        "WHERE status = 'active') AS active_tile_probability_bps, "
        "(SELECT COUNT(*) FROM counterpart_candidates) AS counterpart_candidates, "
        "(SELECT COUNT(*) FROM counterpart_candidates WHERE status = 'candidate') "
        "AS candidate_counterparts, "
        "(SELECT COUNT(*) FROM counterpart_candidates WHERE status = 'confirmed') "
        "AS confirmed_counterparts, "
        "(SELECT COUNT(*) FROM counterpart_candidates WHERE status = 'rejected') "
        "AS rejected_counterparts, "
        "(SELECT COUNT(*) FROM gw_campaigns) AS gw_campaigns, "
        "(SELECT COUNT(*) FROM gw_campaigns WHERE status = 'planned') "
        "AS planned_gw_campaigns, "
        "(SELECT COUNT(*) FROM gw_campaigns WHERE status = 'active') "
        "AS active_gw_campaigns, "
        "(SELECT COUNT(*) FROM gw_campaigns WHERE status = 'completed') "
        "AS completed_gw_campaigns, "
        "(SELECT COUNT(*) FROM gw_campaign_telescopes) AS campaign_telescope_assignments, "
        "(SELECT COUNT(*) FROM gw_campaign_observations) AS campaign_observations, "
        "(SELECT COUNT(*) FROM gw_campaign_observations o "
        "JOIN observing_runs r ON r.code = o.run_code "
        "WHERE r.status = 'completed') AS completed_campaign_observations",
    )
