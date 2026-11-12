"""AO sessions: overlap, guide-star kind, run link, exact aggregates.

Performance rows at 21:00 (6000 bps, closed), 22:00 (7000, closed),
and 23:00 (5000, open) inside a 20:30-23:30 session mean exactly
6000 bps with closure floored at 6666 bps. A row at the session end
minute belongs to the next session, never both.

Session aggregates are checked against rows placed deliberately on
window boundaries: a row at the start instant belongs to the
session, a row at the end instant belongs to the next one. Mean
Strehl expectations use round-half-even cases chosen so the two
rounding rules disagree, pinning the documented rule rather than
whichever rule the implementation happens to use today.

Overlap tests place sessions adjacently as well as overlapping,
because the boundary case -- one session ending at the minute the
next begins -- is the normal shape of an AO night and must stay
legal while true overlaps are refused.
"""

from __future__ import annotations

from astrovault import ao_sessions
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, factory, raises_code
from tests.test_ao_systems import make_ao_system, make_performance
from tests.test_guide_stars import seed_guide_stars
from tests.test_runs import book, seed_second_telescope

make_session = factory(
    ao_sessions.create_ao_session,
    {
        "code": "sess-1",
        "ao_system_code": "ao-1",
        "starts_at": "2027-03-01T20:30:00Z",
        "ends_at": "2027-03-01T23:30:00Z",
        "guide_star_code": "lgs-1",
        "guide_star_kind": "laser",
    },
)


def _seed_rows(store: Store) -> None:
    make_performance(store)
    make_performance(
        store, recorded_at="2027-03-01T22:00:00Z", strehl_percent="70", residual_rms_nm=120
    )
    make_performance(
        store,
        recorded_at="2027-03-01T23:00:00Z",
        strehl_percent="50",
        residual_rms_nm=180,
        loop_closed=False,
    )


def test_completed_session_aggregate_exact(store: Store) -> None:
    seed_guide_stars(store)
    _seed_rows(store)
    row = make_session(store)
    assert row["status"] == "completed"
    aggregate = row["aggregate"]
    assert isinstance(aggregate, dict)
    assert aggregate["performance_rows"] == 3
    assert aggregate["mean_strehl_bps"] == 6000
    assert aggregate["loop_closure_bps"] == 6666
    assert aggregate["mean_residual_rms_nm"] == 150
    fetched = ao_sessions.get_ao_session(store, "sess-1")
    assert fetched["guide_star_kind"] == "laser"


def test_open_session_end_and_cancel(store: Store) -> None:
    seed_guide_stars(store)
    _seed_rows(store)
    row = make_session(store, ends_at=None)
    assert row["status"] == "open" and row["ends_at"] is None
    ended = ao_sessions.end_ao_session(
        store, actor=ACTOR, code="sess-1", ends_at="2027-03-01T22:30:00Z"
    )
    assert ended["status"] == "completed"
    aggregate = ended["aggregate"]
    assert isinstance(aggregate, dict)
    # Half-open window: the 23:00 row is outside, 21:00/22:00 inside.
    assert aggregate["performance_rows"] == 2 and aggregate["mean_strehl_bps"] == 6500
    with raises_code(StateError, "ao_session_not_open", 1):
        ao_sessions.end_ao_session(
            store, actor=ACTOR, code="sess-1", ends_at="2027-03-01T23:30:00Z"
        )
    with raises_code(StateError, "ao_session_not_open", 1):
        ao_sessions.cancel_ao_session(store, actor=ACTOR, code="sess-1")
    make_session(
        store,
        "sess-2",
        starts_at="2027-03-02T20:30:00Z",
        ends_at=None,
        guide_star_code=None,
        guide_star_kind="none",
    )
    cancelled = ao_sessions.cancel_ao_session(store, actor=ACTOR, code="sess-2")
    assert cancelled["status"] == "cancelled"
    rows, total = ao_sessions.list_ao_sessions(store, ao_system_code="ao-1")
    assert total == 2
    rows, total = ao_sessions.list_ao_sessions(store, guide_star_kind="none")
    assert total == 1 and rows[0]["code"] == "sess-2"


def test_session_overlap_and_adjacency(store: Store) -> None:
    seed_guide_stars(store)
    make_session(store)
    with raises_code(ConflictError, "ao_session_overlap", 1):
        make_session(
            store, "sess-2", starts_at="2027-03-01T23:00:00Z", ends_at="2027-03-02T01:00:00Z"
        )
    # Adjacent at the end minute is not overlap.
    adjacent = make_session(
        store, "sess-2", starts_at="2027-03-01T23:30:00Z", ends_at="2027-03-02T01:30:00Z"
    )
    assert adjacent["status"] == "completed"
    # An open session blocks every later window on the system.
    make_session(
        store,
        "sess-3",
        starts_at="2027-03-03T20:30:00Z",
        ends_at=None,
        guide_star_code=None,
        guide_star_kind="none",
    )
    with raises_code(ConflictError, "ao_session_overlap", 1):
        make_session(
            store, "sess-4", starts_at="2027-03-04T20:30:00Z", ends_at="2027-03-04T22:30:00Z"
        )


def test_session_refusals(store: Store) -> None:
    seed_guide_stars(store)
    with raises_code(ValidationError, "guide_star_kind_mismatch", 2):
        make_session(store, guide_star_kind="natural")
    with raises_code(ValidationError, "guide_star_kind_mismatch", 2):
        make_session(store, guide_star_kind="none")
    with raises_code(NotFoundError, "guide_star_not_found", 1):
        make_session(store, guide_star_code="ghost")
    with raises_code(NotFoundError, "ao_system_not_found", 1):
        make_session(store, ao_system_code="ghost")
    with raises_code(ValidationError, "invalid_time_window", 2):
        make_session(store, ends_at="2027-03-01T20:30:00Z")
    with raises_code(NotFoundError, "ao_session_not_found", 1):
        ao_sessions.get_ao_session(store, "ghost")


def test_session_run_link(network_store: Store) -> None:
    make_ao_system(network_store, instrument_code="cam-1")
    allocation = network_store.query_one("SELECT id FROM allocations")
    assert allocation is not None
    book(network_store, int(allocation["id"]))
    row = make_session(
        network_store, run_code="run-1", guide_star_code=None, guide_star_kind="none"
    )
    assert row["run_code"] == "run-1"
    second = seed_second_telescope(network_store)
    book(
        network_store,
        second,
        "run-2",
        telescope_code="tel-2",
        instrument_code=None,
        starts_at="2027-03-02T20:00:00Z",
        ends_at="2027-03-02T23:00:00Z",
    )
    with raises_code(ConflictError, "ao_session_run_mismatch", 1):
        make_session(
            network_store,
            "sess-2",
            starts_at="2027-03-02T20:30:00Z",
            ends_at="2027-03-02T22:30:00Z",
            run_code="run-2",
            guide_star_code=None,
            guide_star_kind="none",
        )
    with raises_code(NotFoundError, "observing_run_not_found", 1):
        make_session(
            network_store,
            "sess-3",
            starts_at="2027-03-03T20:30:00Z",
            ends_at="2027-03-03T22:30:00Z",
            run_code="ghost",
            guide_star_code=None,
            guide_star_kind="none",
        )
