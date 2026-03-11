"""Headline photometry counts, shared by metrics and health.

Split from ``metrics_counts_science`` at the section seam when
photometry arrived: one set-based query, no table loaded into
Python. Points are counted by quality because the rejected
share is the data-quality backlog; standards by status because
only active ones anchor calibration, and a catalogue of
candidates with no active standard is a night that cannot be
calibrated, visible at a glance.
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
