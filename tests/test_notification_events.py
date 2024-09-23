"""Domain events enqueue notifications in the triggering transaction."""

import pytest

from astrovault.notifications import list_notifications
from astrovault.store import Store
from tests.conftest import ACTOR
from tests.test_reviews_allocations import accepted_proposal


def notifications(store: Store, kind: str) -> list[dict]:
    rows, _total = list_notifications(store, kind=kind)
    return rows


def test_proposal_decision_and_allocation_award_notify_pi(store: Store) -> None:
    from astrovault.allocations import award_allocation

    accepted_proposal(store)  # decides prop-1 accepted for pi-1
    decided = notifications(store, "proposal-decided")
    assert len(decided) == 1
    assert decided[0]["recipient_email"] == "pi-1@example.org"
    assert decided[0]["status"] == "pending"
    assert decided[0]["dedupe_key"] == "proposal-decided:prop-1:accepted"
    award_allocation(
        store,
        actor=ACTOR,
        proposal_code="prop-1",
        telescope_code="tel-1",
        allocated_hours="10",
    )
    awarded = notifications(store, "allocation-awarded")
    assert len(awarded) == 1
    assert "600 minutes" in str(awarded[0]["body"])


def test_failed_decision_leaves_no_notification(store: Store) -> None:
    from astrovault.errors import StateError
    from astrovault.proposals import decide_proposal
    from tests.test_proposals import seed_cycle, seed_people, seed_proposal

    seed_people(store)
    seed_cycle(store)
    seed_proposal(store)
    with pytest.raises(StateError):
        decide_proposal(store, actor=ACTOR, code="prop-1", decision="accepted")
    assert notifications(store, "proposal-decided") == []
