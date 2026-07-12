"""Headline minor-planet and occultation counts for metrics/health.

Planets are counted by lifecycle because the lost count is
the recovery backlog; events by status because predicted
events are upcoming work and missed ones are the record of
shadow paths that fell elsewhere; reports by outcome
because the positive share is the campaign yield. One
set-based statement, every count present at zero.
"""

from __future__ import annotations

from astrovault.metrics_counts_ops import counts_row
from astrovault.store import Store


def minor_planet_counts(store: Store) -> dict[str, int]:
    """Planets and events by status, reports by outcome."""
    return counts_row(
        store,
        "SELECT "
        "(SELECT COUNT(*) FROM minor_planets) AS minor_planets, "
        "(SELECT COUNT(*) FROM minor_planets WHERE status = 'numbered') "
        "AS numbered_minor_planets, "
        "(SELECT COUNT(*) FROM minor_planets WHERE status = 'unnumbered') "
        "AS unnumbered_minor_planets, "
        "(SELECT COUNT(*) FROM minor_planets WHERE status = 'lost') "
        "AS lost_minor_planets, "
        "(SELECT COUNT(*) FROM occultation_events) AS occultation_events, "
        "(SELECT COUNT(*) FROM occultation_events WHERE status = 'predicted') "
        "AS predicted_occultations, "
        "(SELECT COUNT(*) FROM occultation_events WHERE status = 'observed') "
        "AS observed_occultations, "
        "(SELECT COUNT(*) FROM occultation_events WHERE status = 'missed') "
        "AS missed_occultations, "
        "(SELECT COUNT(*) FROM occultation_events WHERE status = 'cancelled') "
        "AS cancelled_occultations, "
        "(SELECT COUNT(*) FROM occultation_reports) AS occultation_reports, "
        "(SELECT COUNT(*) FROM occultation_reports WHERE outcome = 'positive') "
        "AS positive_occultation_reports, "
        "(SELECT COUNT(*) FROM occultation_reports WHERE outcome = 'negative') "
        "AS negative_occultation_reports",
    )
