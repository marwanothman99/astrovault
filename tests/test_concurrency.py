"""Two real writers racing the same cap/slot: exactly one may win.

Each thread opens its own Store connection to the same file and both are
released by a barrier, so the check-then-write rules genuinely contend for
the BEGIN IMMEDIATE write lock (busy_timeout makes the loser wait, then
re-read and fail with the typed conflict). No monkeypatching.
"""

import threading
from collections.abc import Callable
from pathlib import Path

from astrovault.allocations import award_allocation
from astrovault.errors import ConflictError
from astrovault.runs import create_run
from astrovault.store import Store
from tests.conftest import ACTOR
from tests.test_reviews_allocations import accepted_proposal
from tests.test_runs import NIGHT, seed_network


def race(db: Path, attempts: list[Callable[[Store], object]]) -> list[object]:
    barrier = threading.Barrier(len(attempts))
    results: list[object] = []

    def worker(attempt: Callable[[Store], object]) -> None:
        with Store(db) as store:
            barrier.wait(timeout=10)
            try:
                results.append(attempt(store))
            except ConflictError as error:
                results.append(error)

    threads = [threading.Thread(target=worker, args=(attempt,)) for attempt in attempts]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    assert not any(thread.is_alive() for thread in threads)
    return results


def test_concurrent_awards_cannot_jointly_overrun_cap(tmp_path: Path) -> None:
    db = tmp_path / "race.db"
    with Store(db) as store:
        accepted_proposal(store)  # requested 40 hours
    award = lambda store: award_allocation(  # noqa: E731
        store,
        actor=ACTOR,
        proposal_code="prop-1",
        telescope_code="tel-1",
        allocated_hours="30",  # two of these cannot both fit in 40
    )
    results = race(db, [award, award])
    successes = [r for r in results if isinstance(r, dict)]
    conflicts = [r for r in results if isinstance(r, ConflictError)]
    assert len(successes) == 1
    assert len(conflicts) == 1
    assert conflicts[0].code == "allocation_exceeds_requested"
    with Store(db) as store:
        total = store.query_one(
            "SELECT COALESCE(SUM(allocated_minutes), 0) AS total FROM allocations "
            "WHERE status = 'awarded'"
        )
        assert total is not None and total["total"] == 1800


def test_concurrent_run_booking_same_telescope_slot(tmp_path: Path) -> None:
    db = tmp_path / "race.db"
    with Store(db) as store:
        allocation_id = seed_network(store, hours="20")

    def booking(code: str, observer: str) -> Callable[[Store], object]:
        return lambda store: create_run(
            store,
            actor=ACTOR,
            code=code,
            allocation_id=allocation_id,
            telescope_code="tel-1",
            observer_code=observer,
            starts_at=f"{NIGHT}T20:00:00Z",
            ends_at=f"{NIGHT}T23:00:00Z",
        )

    results = race(db, [booking("run-a", "pi-1"), booking("run-b", "co-1")])
    successes = [r for r in results if isinstance(r, dict)]
    conflicts = [r for r in results if isinstance(r, ConflictError)]
    assert len(successes) == 1
    assert len(conflicts) == 1
    assert conflicts[0].code == "telescope_overlap"
    with Store(db) as store:
        rows = store.query("SELECT code FROM observing_runs WHERE status != 'cancelled'")
        assert len(rows) == 1


def test_concurrent_archiving_cannot_overrun_capacity(tmp_path: Path) -> None:
    from astrovault.archive import archive_product, create_archive_location, get_archive_location
    from astrovault.products import validate_product
    from tests.test_exposures import seed_run_with_target
    from tests.test_products import product

    db = tmp_path / "race.db"
    with Store(db) as store:
        seed_run_with_target(store)
        create_archive_location(
            store, actor=ACTOR, code="tape-1", name="Tape", medium="tape", capacity_bytes=1500
        )
        for code in ("raw-1", "raw-2"):
            product(store, code, size_bytes=1000)  # either fits, both do not
            validate_product(store, actor=ACTOR, code=code)

    def archiving(code: str) -> Callable[[Store], object]:
        return lambda store: archive_product(store, actor=ACTOR, code=code, location_code="tape-1")

    results = race(db, [archiving("raw-1"), archiving("raw-2")])
    successes = [r for r in results if isinstance(r, dict)]
    conflicts = [r for r in results if isinstance(r, ConflictError)]
    assert len(successes) == 1
    assert len(conflicts) == 1
    assert conflicts[0].code == "archive_capacity_exceeded"
    with Store(db) as store:
        here = get_archive_location(store, "tape-1")
        assert here["used_bytes"] == 1000 and here["free_bytes"] == 500


def test_concurrent_bookings_cannot_jointly_overrun_capacity(tmp_path: Path) -> None:
    from astrovault.bookings import create_booking
    from tests.test_maintenance import seed_assets
    from tests.test_visitor_programs import open_program

    db = tmp_path / "race.db"
    with Store(db) as store:
        seed_assets(store)
        open_program(store, capacity=4)

    def booking(code: str) -> Callable[[Store], object]:
        return lambda store: create_booking(
            store,
            actor=ACTOR,
            code=code,
            program_code="pub-night",
            visitor_name=f"Visitor {code}",
            visitor_email=f"{code}@example.org",
            party_size=3,  # two parties of 3 cannot both fit in 4 seats
        )

    results = race(db, [booking("bk-a"), booking("bk-b")])
    successes = [r for r in results if isinstance(r, dict)]
    conflicts = [r for r in results if isinstance(r, ConflictError)]
    assert len(successes) == 1 and len(conflicts) == 1
    assert conflicts[0].code == "program_capacity_exceeded"
    with Store(db) as store:
        row = store.query_one(
            "SELECT COALESCE(SUM(party_size), 0) AS seats FROM bookings "
            "WHERE status = 'confirmed'"
        )
        assert row is not None and row["seats"] == 3


def test_concurrent_payments_cannot_jointly_overpay(tmp_path: Path) -> None:
    from astrovault.invoice_payments import record_payment
    from tests.test_invoices import issued_invoice
    from tests.test_maintenance import seed_assets

    db = tmp_path / "race.db"
    with Store(db) as store:
        seed_assets(store)
        issued_invoice(store)  # $240 total

    def payment() -> Callable[[Store], object]:
        return lambda store: record_payment(
            store,
            actor=ACTOR,
            invoice_code="inv-1",
            amount="200.00",  # two of these cannot both fit in $240
            paid_on="2027-05-10",
            method="card",
        )

    results = race(db, [payment(), payment()])
    successes = [r for r in results if isinstance(r, dict)]
    conflicts = [r for r in results if isinstance(r, ConflictError)]
    assert len(successes) == 1 and len(conflicts) == 1
    assert conflicts[0].code == "invoice_overpayment"
    with Store(db) as store:
        row = store.query_one(
            "SELECT COALESCE(SUM(amount_cents), 0) AS cents FROM invoice_payments"
        )
        assert row is not None and row["cents"] == 20_000
