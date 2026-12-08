"""Operational metrics: record counts by status for the main entities.

One literal by-status query per entity (``entity_registry``), so no
table name is interpolated; each is an indexed ``GROUP BY status``.
Entity names in the result are the operator-facing singular nouns
used by the audit trail. The headline section counts live at
their seams in ``metrics_counts_ops`` and
``metrics_counts_science`` (and the facility, preservation, and
safety domains' own count functions); ``summary_counts`` assembles
them for metrics and health alike.

What metrics are for
--------------------
The metrics summary is the operator's glanceable answer to "is
the system healthy and how much is in it": entity counts by
status, headline science counts, and the backlog-shaped numbers
(pending, overdue, rejected) that indicate work waiting. It is
deliberately not a reporting surface -- no time series, no
grouping beyond status, no filters -- because a glanceable
surface that grows query options stops being glanceable and
starts being a second, worse query language. Anything that
needs a filter has a list command; anything that needs history
has the audit trail.

Consistency across surfaces
---------------------------
The same counts feed the JSON summary, the health endpoint,
and the Prometheus rendering, from the same section functions,
so the three surfaces cannot disagree. A section joins all
three in one commit or none: a count visible in Prometheus but
absent from health is how an alert fires for a condition the
operator cannot see in the tool they open first.

Counts, not conclusions
-----------------------
Metrics report counts and let operators conclude. A derived
"health score" would embed judgement nobody reviewed and hide
the backlog number that actually needs action. The surface
stays factual so that two operators reading it argue about
what to do, not about what the number means.

Freshness is the caller's to judge
---------------------------------
Counts are computed at request time from the live database;
there is no cache to invalidate and no staleness window to
explain. The statements are cheap enough that caching would
buy nothing and cost the guarantee that the number describes
now.

Sections are named for readers
-----------------------------
Section names describe the reader's question -- operations,
science, photometry -- not the tables counted. A reader
scanning the summary navigates by question; the mapping from
section to tables is the section function's business.

No derived scores
-----------------
The summary contains counts and only counts. Any ratio or
score an operator wants can be computed from counts whose
definitions are stated; a precomputed score would embed a
definition nobody can inspect from the payload.

The summary is a glance, not a query
------------------------------------
No filters, no grouping options, no time ranges: the summary
answers the same questions every time so that change over time
is visible at a glance. Anything parameterised belongs to a
list or report command built for it.
"""

from __future__ import annotations

from astrovault.entity_registry import status_counts
from astrovault.facility import facility_counts
from astrovault.metrics_counts_ao import ao_counts
from astrovault.metrics_counts_astrometry import astrometry_counts
from astrovault.metrics_counts_gw import gw_counts
from astrovault.metrics_counts_microlensing import microlensing_counts
from astrovault.metrics_counts_minor_planets import minor_planet_counts
from astrovault.metrics_counts_ops import (
    billing_counts,
    engineering_counts,
    pipeline_counts,
    staffing_counts,
    survey_counts,
    tac_counts,
)
from astrovault.metrics_counts_photometry import photometry_counts
from astrovault.metrics_counts_radio import radio_counts
from astrovault.metrics_counts_science import (
    exoplanet_counts,
    funding_counts,
    optics_counts,
    publication_counts,
    release_counts,
    spectroscopy_counts,
    vo_counts,
)
from astrovault.preservation import preservation_counts
from astrovault.safety_common import safety_counts
from astrovault.store import Store


def summary_counts(store: Store) -> dict[str, object]:
    """The headline summaries metrics and health both report."""
    return {
        "safety": safety_counts(store),
        "billing": billing_counts(store),
        "staffing": staffing_counts(store),
        "pipeline": pipeline_counts(store),
        "tac": tac_counts(store),
        "engineering": engineering_counts(store),
        "surveys": survey_counts(store),
        "funding": funding_counts(store),
        "releases": release_counts(store),
        "preservation": preservation_counts(store),
        "facilities": facility_counts(store),
        "optics": optics_counts(store),
        "publications": publication_counts(store),
        "vo": vo_counts(store),
        "exoplanets": exoplanet_counts(store),
        "spectroscopy": spectroscopy_counts(store),
        "photometry": photometry_counts(store),
        "astrometry": astrometry_counts(store),
        "minor_planets": minor_planet_counts(store),
        "microlensing": microlensing_counts(store),
        "radio": radio_counts(store),
        "ao": ao_counts(store),
        "gw": gw_counts(store),
    }


def metrics(store: Store) -> dict[str, object]:
    # One literal by-status query per registry entry, so no table
    # name is interpolated; each is an indexed GROUP BY status.
    by_status = status_counts(store)
    totals = store.query_one(
        "SELECT (SELECT COUNT(*) FROM reviews) AS reviews, "
        "(SELECT COUNT(*) FROM audit_log) AS audit_entries, "
        "(SELECT COALESCE(SUM(used_bytes), 0) FROM archive_locations) AS archive_used_bytes, "
        "(SELECT COALESCE(SUM(capacity_bytes), 0) FROM archive_locations) "
        "AS archive_capacity_bytes"
    )
    return {
        "by_status": by_status,
        "totals": {label: sum(counts.values()) for label, counts in by_status.items()},
        "reviews": int(totals["reviews"]) if totals else 0,
        "audit_entries": int(totals["audit_entries"]) if totals else 0,
        "archive_used_bytes": int(totals["archive_used_bytes"]) if totals else 0,
        "archive_capacity_bytes": int(totals["archive_capacity_bytes"]) if totals else 0,
        **summary_counts(store),
    }
