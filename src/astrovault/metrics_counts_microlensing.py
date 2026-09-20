"""Headline alert-stream and microlensing counts for metrics/health.

Streams are counted by status because a paused feed is an
ingest gap; packets by status because new packets are the
triage backlog and duplicates measure feed behaviour; events
by status because ongoing events are tonight's follow-up
candidates. One set-based statement, every count present at
zero.
Headline counts, one statement
-----------------------------
The counts are a single set-based statement through the shared
counts helper, with every status present even at zero, so a
dashboard series never appears or disappears as events move
through their lifecycle. Packet counts by status are the feed
health signal: a rising duplicate share is provider behaviour,
and a growing ``new`` backlog is triage debt.
Stream counts by status sit beside packet counts so a paused
feed with a growing backlog reads as one story: the pause is
visible in the same scrape that shows packets waiting. Event
counts by status separate live work from closed history, and
the observation-link count shows whether stated fits are
actually being judged against photometry or merely declared.
"""

from __future__ import annotations

from astrovault.metrics_counts_ops import counts_row
from astrovault.store import Store


def microlensing_counts(store: Store) -> dict[str, int]:
    """Streams, packets, and events by status, plus observation links."""
    return counts_row(
        store,
        "SELECT "
        "(SELECT COUNT(*) FROM alert_streams) AS alert_streams, "
        "(SELECT COUNT(*) FROM alert_streams WHERE status = 'active') "
        "AS active_alert_streams, "
        "(SELECT COUNT(*) FROM alert_streams WHERE status = 'paused') "
        "AS paused_alert_streams, "
        "(SELECT COUNT(*) FROM alert_streams WHERE status = 'retired') "
        "AS retired_alert_streams, "
        "(SELECT COUNT(*) FROM alert_packets) AS alert_packets, "
        "(SELECT COUNT(*) FROM alert_packets WHERE status = 'new') "
        "AS new_alert_packets, "
        "(SELECT COUNT(*) FROM alert_packets WHERE status = 'triaged') "
        "AS triaged_alert_packets, "
        "(SELECT COUNT(*) FROM alert_packets WHERE status = 'promoted') "
        "AS promoted_alert_packets, "
        "(SELECT COUNT(*) FROM alert_packets WHERE status = 'rejected') "
        "AS rejected_alert_packets, "
        "(SELECT COUNT(*) FROM alert_packets WHERE status = 'duplicate') "
        "AS duplicate_alert_packets, "
        "(SELECT COUNT(*) FROM microlensing_events) AS microlensing_events, "
        "(SELECT COUNT(*) FROM microlensing_events WHERE status = 'ongoing') "
        "AS ongoing_microlensing_events, "
        "(SELECT COUNT(*) FROM microlensing_events WHERE status = 'peak-passed') "
        "AS peak_passed_microlensing_events, "
        "(SELECT COUNT(*) FROM microlensing_events WHERE status = 'completed') "
        "AS completed_microlensing_events, "
        "(SELECT COUNT(*) FROM microlensing_events WHERE status = 'false-alarm') "
        "AS false_alarm_microlensing_events, "
        "(SELECT COUNT(*) FROM microlensing_observations) "
        "AS microlensing_observations",
    )
