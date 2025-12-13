"""Exoplanet edge cases: paging, spellings, horizons, and CLI exits.

These pin the seams the main suites do not: integer micro-day
spellings at the CLI, priority paging over a ranked list, an
altitude limit of zero (darkness alone decides), a horizon that
ends before the next window, periodogram bounds given in
micro-days, phase folding from the default epoch, candidate
paging past the end, and the partial-answer exit codes a cron
job would alert on. Each expectation is derived from the seeded
scenario in ``tests/exoplanet_seed.py``: centres at 04:00 UTC
every 2.5 days from 2027-03-01, alternating night and day.
"""

from pathlib import Path

from astrovault import exoplanet_candidates as candidates
from astrovault import rv_periodogram
from astrovault import transit_ephemeris as ephemeris
from astrovault.registry_common import Page
from astrovault.store import Store
from tests.conftest import json_cmd, run_cmd
from tests.exoplanet_seed import (
    make_candidate,
    observable_window,
    priority_report,
    seed_candidate,
)
from tests.test_rv_periodogram import record_rv, seed_sinusoid


def test_candidate_paging_past_the_end(candidate_store: Store) -> None:
    make_candidate(candidate_store, "hd1-c", name="HD 1 c")
    make_candidate(candidate_store, "hd1-d", name="HD 1 d")
    rows, total = candidates.list_candidates(candidate_store, Page(limit=2, offset=2))
    assert total == 3 and [row["code"] for row in rows] == ["hd1-d"]
    rows, total = candidates.list_candidates(candidate_store, Page(limit=2, offset=9))
    assert rows == [] and total == 3
    rows, _total = candidates.list_candidates(candidate_store, Page(status="confirmed"))
    assert rows == []


def test_predict_limit_at_page_cap(store: Store) -> None:
    seed_candidate(store, period_days="0.01", duration_minutes=30)
    payload = ephemeris.predict_transits(
        store, "hd1-b", from_date="2027-03-01", to_date="2027-03-31", limit=500
    )
    assert len(payload["records"]) == 500  # type: ignore[arg-type]
    assert payload["total"] > 2900 and payload["truncated"] is True


def test_observable_zero_altitude_limit_still_needs_darkness(candidate_store: Store) -> None:
    payload = observable_window(candidate_store, min_altitude_deg=0.0, min_coverage_bps=0)
    records = payload["records"]
    assert isinstance(records, list)
    daylight = [row for row in records if row["cycle"] in (1, 3)]
    # Even at a horizon altitude limit, daylight windows stay
    # uncovered and darkness is among the stated reasons.
    assert all(row["coverage_bps"] == 0 for row in daylight)
    assert all("not_dark_during_transit" in row["reasons"] for row in daylight)
    night = [row for row in records if row["cycle"] in (0, 2, 4)]
    assert all(row["coverage_bps"] == 10_000 for row in night)


def test_priority_paging_and_short_horizon(candidate_store: Store) -> None:
    make_candidate(candidate_store, "hd1-c", name="HD 1 c", period_days="5", status="confirmed")
    make_candidate(candidate_store, "hd1-d", name="HD 1 d", period_days="7")
    page = priority_report(
        candidate_store,
        from_date="2027-03-02",
        horizon_days=2,
        throughput_bps=5000,
        limit=2,
        offset=2,
    )
    assert page["total"] == 3 and len(page["records"]) == 1  # type: ignore[arg-type]
    assert page["records"][0]["rank"] == 3  # type: ignore[index]
    # From 2027-03-02 the next night centre is 2027-03-06, outside
    # a two-day horizon for the 2.5-day candidate's day centres.
    full = priority_report(
        candidate_store, from_date="2027-03-02", horizon_days=2, throughput_bps=5000
    )
    by_code = {row["candidate_code"]: row for row in full["records"]}  # type: ignore[union-attr]
    assert by_code["hd1-b"]["reasons"] == ["no_observable_transit_in_horizon"]


def test_periodogram_micro_day_bound_spelling(candidate_store: Store) -> None:
    seed_sinusoid(candidate_store)
    payload = rv_periodogram.periodogram(
        candidate_store,
        target_code="hd1",
        min_period_micro_days=1_000_000,
        max_period_micro_days=30_000_000,
        top=3,
    )
    assert payload["min_period_days"] == "1" and payload["max_period_days"] == "30"
    assert len(payload["records"]) == 3  # type: ignore[arg-type]


def test_phase_fold_default_epoch_is_first_velocity(candidate_store: Store) -> None:
    record_rv(candidate_store, "2027-03-01T04:00:00Z", 1000)
    record_rv(candidate_store, "2027-03-02T10:00:00Z", -1000)
    payload = rv_periodogram.phase_fold(
        candidate_store, target_code="hd1", period_micro_days=2_500_000, bins=2
    )
    assert payload["epoch_at"] == "2027-03-01T04:00:00Z"
    records = payload["records"]
    assert isinstance(records, list)
    # Second velocity is 1.25 days later: exactly half a cycle.
    assert [row["mean_milli_m_s"] for row in records] == [1000, -1000]


def test_cli_partial_and_error_exit_codes(blank_db: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    db = blank_db
    for command in (
        'site create cerro-alto --name "Cerro Alto" --latitude -30.2 '
        "--longitude -70.7 --elevation-m 2200",
        "target create hd1 --name HD1 --object-type star --ra-deg 148 "
        "--dec-deg -30 --magnitude 10",
        "instrument create cam-1 --name Camera --kind imager",
        "candidate create hd1-b --target hd1 --name HD1b "
        "--period-micro-days 10000 --epoch-micro-days 2461465666667 "
        "--duration-minutes 60 --depth-ppm 10000",
    ):
        assert run_cmd(db, command) == 0, command
    capsys.readouterr()
    # A month of 0.01-day centres cannot fit one page: exit 1.
    code, payload = json_cmd(db, capsys, "transit predict hd1-b --from 2027-03-01 --to 2027-03-31")
    assert code == 1 and payload["truncated"] is True
    # Unknown candidate is a typed not-found, exit 1, on stderr.
    code, _payload = json_cmd(
        db, capsys, "transit predict ghost-b --from 2027-03-01 --to 2027-03-02"
    )
    assert code == 1
    # Unusable period text is a validation error, exit 2.
    code, _payload = json_cmd(
        db,
        capsys,
        "candidate create bad-b --target hd1 --name Bad --period-days 2.5000001 "
        "--epoch-days 2461465.666667 --duration-minutes 60 --depth-ppm 100",
    )
    assert code == 2
    # Priority over a short-period candidate still answers.
    code, ranked = json_cmd(
        db,
        capsys,
        "candidate priority --site cerro-alto --instrument cam-1 "
        "--from 2027-03-01 --horizon-days 7 --throughput-bps 5000",
    )
    assert code in (0, 1) and ranked["total"] == 1
