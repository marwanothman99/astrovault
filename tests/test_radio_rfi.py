"""RFI events and overlap boundaries in time and frequency.

The seeded observation runs 20:00-22:00 in a 1370.406 to
1470.406 MHz band. Boundary cases are stated against those
exact edges: an event ending at 20:00 touches in time and does
not flag; an event whose range starts exactly at the band's
upper edge shares that frequency and does flag.
"""

from __future__ import annotations

from astrovault import radio_rfi
from astrovault.errors import NotFoundError, StateError, ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, factory, raises_code
from tests.test_radio_observations import seed_observation

make_rfi = factory(
    radio_rfi.record_rfi_event,
    {
        "site_code": "cerro-alto",
        "starts_at": "2027-03-01T21:00:00Z",
        "ends_at": "2027-03-01T21:30:00Z",
        "frequency_min_mhz": "1400",
        "frequency_max_mhz": "1450",
        "strength_db": "12.5",
        "source": "satellite",
    },
)


def test_record_and_mitigate_rfi(radio_store: Store) -> None:
    seed_observation(radio_store)
    row = make_rfi(radio_store)
    assert row["strength_db_tenths"] == 125 and row["strength_db"] == "12.5"
    assert row["frequency_min_mhz"] == "1400" and row["status"] == "open"
    fetched = radio_rfi.get_rfi_event(radio_store, int(row["id"]))
    assert fetched["source"] == "satellite"
    mitigated = radio_rfi.set_rfi_status(
        radio_store, actor=ACTOR, event_id=int(row["id"]), status="mitigated"
    )
    assert mitigated["status"] == "mitigated"
    with raises_code(StateError, "already_in_state", 1):
        radio_rfi.set_rfi_status(
            radio_store, actor=ACTOR, event_id=int(row["id"]), status="mitigated"
        )
    reopened = radio_rfi.set_rfi_status(
        radio_store, actor=ACTOR, event_id=int(row["id"]), status="open"
    )
    assert reopened["status"] == "open"
    rows, total = radio_rfi.list_rfi_events(radio_store, source="satellite")
    assert total == 1 and rows[0]["id"] == row["id"]


def test_rfi_refusals(radio_store: Store) -> None:
    seed_observation(radio_store)
    with raises_code(ValidationError, "blank_field", 2):
        make_rfi(radio_store, site_code=None)
    with raises_code(ValidationError, "invalid_frequency_range", 2):
        make_rfi(radio_store, frequency_min_mhz="1500")
    with raises_code(ValidationError, "invalid_choice", 2):
        make_rfi(radio_store, source="aliens")
    with raises_code(NotFoundError, "site_not_found", 1):
        make_rfi(radio_store, site_code="ghost")
    with raises_code(NotFoundError, "rfi_event_not_found", 1):
        radio_rfi.get_rfi_event(radio_store, 999)


def test_overlap_flags_site_event(radio_store: Store) -> None:
    seed_observation(radio_store)
    event = make_rfi(radio_store)
    report = radio_rfi.rfi_overlap_report(radio_store)
    assert report["ok"] is False and report["flagged_observations"] == 1
    assert report["observations_checked"] == 1
    row = report["rows"][0]  # type: ignore[index]
    assert row["observation_code"] == "obs-1"
    assert row["rfi_event_ids"] == [event["id"]]
    scoped = radio_rfi.rfi_overlap_report(radio_store, observation_code="obs-1")
    assert scoped["flagged_observations"] == 1
    by_array = radio_rfi.rfi_overlap_report(radio_store, array_code="array-1")
    assert by_array["ok"] is False


def test_overlap_time_boundary_does_not_flag(radio_store: Store) -> None:
    seed_observation(radio_store)
    make_rfi(
        radio_store,
        starts_at="2027-03-01T19:00:00Z",
        ends_at="2027-03-01T20:00:00Z",
    )
    make_rfi(
        radio_store,
        starts_at="2027-03-01T22:00:00Z",
        ends_at="2027-03-01T23:00:00Z",
    )
    report = radio_rfi.rfi_overlap_report(radio_store)
    assert report["ok"] is True and report["flagged_observations"] == 0


def test_overlap_frequency_edge_flags(radio_store: Store) -> None:
    seed_observation(radio_store)
    # Range starts exactly at the 1470.406 MHz upper band edge.
    make_rfi(radio_store, frequency_min_mhz="1470.406", frequency_max_mhz="1500")
    report = radio_rfi.rfi_overlap_report(radio_store)
    assert report["flagged_observations"] == 1


def test_overlap_outside_band_and_mitigated(radio_store: Store) -> None:
    seed_observation(radio_store)
    make_rfi(radio_store, frequency_min_mhz="1500", frequency_max_mhz="1600")
    event = make_rfi(radio_store)
    radio_rfi.set_rfi_status(
        radio_store, actor=ACTOR, event_id=int(event["id"]), status="mitigated"
    )
    report = radio_rfi.rfi_overlap_report(radio_store)
    assert report["ok"] is True
    included = radio_rfi.rfi_overlap_report(radio_store, include_mitigated=True)
    assert included["flagged_observations"] == 1
    row = included["rows"][0]  # type: ignore[index]
    assert row["rfi_event_ids"] == [event["id"]]
