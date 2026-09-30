"""Headline radio counts for metrics and health.

Antennas and arrays are counted by status because an offline
dish is lost baseline and a maintenance array is lost coverage;
observations by status because scheduled and observing blocks
are tonight's radio programme; RFI events by status because
open interference is the number an operator watches after a
flagged observation. Membership rows are counted whole, since
the member total is what baseline counts derive from. One
set-based statement, every count present at zero, so a
dashboard series never appears or disappears as hardware moves
through its lifecycle.

Reading the radio section
-------------------------
The counts answer three glanceable questions. Is the hardware
whole: operational antennas against maintenance and offline,
arrays likewise. Is tonight's programme moving: scheduled and
observing blocks against completed, failed, and cancelled.
Is the spectrum clean: open RFI events against mitigated.
Membership rows ride along because a falling member count
with steady antenna counts means reconfiguration, not loss,
and the distinction matters before anyone orders a dish.
Like every headline section, these are counts and only
counts; ratios, filling factors, and overlap judgements
belong to the reports that state their definitions, not to
a scrape an alert rule might silently depend on.
"""

from __future__ import annotations

from astrovault.metrics_counts_ops import counts_row
from astrovault.store import Store


def radio_counts(store: Store) -> dict[str, int]:
    """Antennas, arrays, membership, observations, and RFI by status."""
    return counts_row(
        store,
        "SELECT "
        "(SELECT COUNT(*) FROM antennas) AS antennas, "
        "(SELECT COUNT(*) FROM antennas WHERE status = 'operational') "
        "AS operational_antennas, "
        "(SELECT COUNT(*) FROM antennas WHERE status = 'maintenance') "
        "AS maintenance_antennas, "
        "(SELECT COUNT(*) FROM antennas WHERE status = 'offline') "
        "AS offline_antennas, "
        "(SELECT COUNT(*) FROM antenna_arrays) AS antenna_arrays, "
        "(SELECT COUNT(*) FROM antenna_arrays WHERE status = 'operational') "
        "AS operational_antenna_arrays, "
        "(SELECT COUNT(*) FROM antenna_arrays WHERE status = 'maintenance') "
        "AS maintenance_antenna_arrays, "
        "(SELECT COUNT(*) FROM antenna_arrays WHERE status = 'offline') "
        "AS offline_antenna_arrays, "
        "(SELECT COUNT(*) FROM array_antennas) AS array_antennas, "
        "(SELECT COUNT(*) FROM radio_observations) AS radio_observations, "
        "(SELECT COUNT(*) FROM radio_observations WHERE status = 'scheduled') "
        "AS scheduled_radio_observations, "
        "(SELECT COUNT(*) FROM radio_observations WHERE status = 'observing') "
        "AS observing_radio_observations, "
        "(SELECT COUNT(*) FROM radio_observations WHERE status = 'completed') "
        "AS completed_radio_observations, "
        "(SELECT COUNT(*) FROM radio_observations WHERE status = 'failed') "
        "AS failed_radio_observations, "
        "(SELECT COUNT(*) FROM radio_observations WHERE status = 'cancelled') "
        "AS cancelled_radio_observations, "
        "(SELECT COUNT(*) FROM rfi_events) AS rfi_events, "
        "(SELECT COUNT(*) FROM rfi_events WHERE status = 'open') AS open_rfi_events, "
        "(SELECT COUNT(*) FROM rfi_events WHERE status = 'mitigated') "
        "AS mitigated_rfi_events",
    )
