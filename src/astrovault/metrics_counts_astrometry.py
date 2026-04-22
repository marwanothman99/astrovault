"""Headline astrometry counts, shared by metrics and health.

Solutions are counted by status because the active count is
the calibration coverage signal: exposures with no active
solution are frames whose pixels cannot be read as sky yet,
and a growing draft pile is fits nobody has adopted.
Measurements are counted by quality for the same reason
photometry points are -- the rejected share is the
data-quality backlog -- and distinct measured targets beside
them says how much of the catalogue has a position series at
all. One set-based statement, no table loaded into Python,
every count present at zero: a missing key and a zero count
mean different things to a dashboard, and only one of them is
an empty catalogue.
"""

from __future__ import annotations

from astrovault.metrics_counts_ops import counts_row
from astrovault.store import Store


def astrometry_counts(store: Store) -> dict[str, int]:
    """Solutions by status, measurements by quality, measured targets."""
    return counts_row(
        store,
        "SELECT "
        "(SELECT COUNT(*) FROM astrometric_solutions) AS astrometric_solutions, "
        "(SELECT COUNT(*) FROM astrometric_solutions WHERE status = 'draft') "
        "AS draft_astrometric_solutions, "
        "(SELECT COUNT(*) FROM astrometric_solutions WHERE status = 'active') "
        "AS active_astrometric_solutions, "
        "(SELECT COUNT(*) FROM astrometric_solutions WHERE status = 'superseded') "
        "AS superseded_astrometric_solutions, "
        "(SELECT COUNT(*) FROM position_measurements) AS position_measurements, "
        "(SELECT COUNT(*) FROM position_measurements WHERE quality = 'good') "
        "AS good_position_measurements, "
        "(SELECT COUNT(*) FROM position_measurements WHERE quality = 'suspect') "
        "AS suspect_position_measurements, "
        "(SELECT COUNT(*) FROM position_measurements WHERE quality = 'rejected') "
        "AS rejected_position_measurements, "
        "(SELECT COUNT(DISTINCT target_code) FROM position_measurements) "
        "AS measured_targets",
    )
