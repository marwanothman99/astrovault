"""Planet candidates and exact transit ephemeris prediction.

Hand-computed: epoch JD 2461465.666667 is 2027-03-01T04:00:00Z
(2461465.5 is that midnight, plus 1/6 day); a 2.5-day period puts
cycle -1 at 2027-02-26T16:00Z and cycle 2 at 2027-03-06T04:00Z.
Padding with epoch sigma 500 and period sigma 100 micro-days is
500 at cycle 0, ceil(sqrt(500^2+100^2)) = ceil(509.90) = 510 at
cycle 1, and ceil(sqrt(500^2+1000^2)) = ceil(1118.03) = 1119 at
cycle 10. 500 micro-days of padding is 500*36/25 = 720
milli-minutes exactly.
"""

import pytest

from astrovault import exoplanet_candidates as candidates
from astrovault import targets
from astrovault import transit_ephemeris as ephemeris
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.registry_common import Page
from astrovault.store import Store
from tests.conftest import ACTOR, make_target, raises_code
from tests.exoplanet_seed import EPOCH_MICRO, make_candidate, seed_candidate, seed_network


def test_create_candidate_records_initial_ephemeris_version(store: Store) -> None:
    row = seed_candidate(store, period_uncertainty_micro_days=100, epoch_uncertainty_micro_days=500)
    assert row["period_days"] == "2.5" and row["epoch_days"] == "2461465.666667"
    assert row["period_uncertainty_days"] == "0.0001"
    assert row["epoch_uncertainty_days"] == "0.0005"
    assert row["status"] == "candidate" and row["discovery_method"] == "transit"
    fetched = candidates.get_candidate(store, "hd1-b")
    assert fetched["ephemeris_version"] == 1
    versions = store.query("SELECT * FROM ephemeris_versions")
    assert len(versions) == 1
    assert versions[0]["source"] == "initial" and versions[0]["applied_by"] == ACTOR
    assert versions[0]["period_micro_days"] == 2_500_000
    audit = store.query("SELECT action FROM audit_log WHERE entity_id = 'hd1-b'")
    assert [entry["action"] for entry in audit] == ["candidate.create"]


def test_create_candidate_exact_micro_units(store: Store) -> None:
    seed_network(store)
    row = make_candidate(
        store,
        period_days=None,
        period_micro_days=3_500_001,
        epoch_days=None,
        epoch_micro_days=EPOCH_MICRO + 1,
        discovery_method="radial-velocity",
        status="confirmed",
    )
    assert row["period_days"] == "3.500001" and row["status"] == "confirmed"


def test_create_candidate_refusals(store: Store) -> None:
    seed_candidate(store)
    with raises_code(ConflictError, "candidate_exists"):
        make_candidate(store)
    with raises_code(NotFoundError, "target_not_found"):
        make_candidate(store, "ghost-b", target_code="ghost-1")
    with raises_code(ValidationError, "ambiguous_quantity"):
        make_candidate(store, "amb-b", period_micro_days=2_500_000)
    with raises_code(ValidationError, "blank_field"):
        make_candidate(store, "none-b", period_days=None)
    with raises_code(ValidationError, "fractional_micro"):
        make_candidate(store, "fine-b", period_days="2.5000001")
    with raises_code(ValidationError, "out_of_range"):
        make_candidate(store, "fast-b", period_days="0.001")
    assert make_candidate(store, "old-b", epoch_days="2400000")["epoch_days"] == "2400000"
    with raises_code(ValidationError, "out_of_range"):
        make_candidate(store, "older-b", epoch_days="2399999.999999")
    with raises_code(ValidationError, "out_of_range"):
        make_candidate(store, "unc-b", period_uncertainty_micro_days=1_250_001)
    with raises_code(ValidationError, "out_of_range"):
        make_candidate(store, "dur-b", duration_minutes=2881)
    with raises_code(ValidationError, "out_of_range"):
        make_candidate(store, "deep-b", depth_ppm=1_000_001)
    with raises_code(ValidationError, "invalid_choice"):
        make_candidate(store, "meth-b", discovery_method="dowsing")
    with raises_code(ValidationError, "invalid_choice"):
        make_candidate(store, "stat-b", status="maybe")


def test_candidate_on_retired_target_refused(store: Store) -> None:
    seed_network(store)
    targets.set_target_status(store, actor=ACTOR, code="hd1", status="retired")
    with raises_code(StateError, "target_retired"):
        make_candidate(store)


def test_candidate_update_and_status_lifecycle(store: Store) -> None:
    seed_candidate(store)
    updated = candidates.update_candidate(
        store,
        actor=ACTOR,
        code="hd1-b",
        name="HD 1 b (revised)",
        duration_minutes=200,
        depth_ppm=9_500,
        discovery_method="transit-timing",
        notes="depth from 2027 photometry",
    )
    assert updated["duration_minutes"] == 200 and updated["depth_ppm"] == 9_500
    assert updated["period_micro_days"] == 2_500_000  # ephemeris untouched
    with raises_code(ValidationError, "no_changes"):
        candidates.update_candidate(store, actor=ACTOR, code="hd1-b")
    with raises_code(NotFoundError, "candidate_not_found"):
        candidates.update_candidate(store, actor=ACTOR, code="ghost-b", name="Ghost")
    with raises_code(ValidationError, "out_of_range"):
        candidates.update_candidate(store, actor=ACTOR, code="hd1-b", depth_ppm=0)
    confirmed = candidates.set_candidate_status(
        store, actor=ACTOR, code="hd1-b", status="confirmed"
    )
    assert confirmed["status"] == "confirmed"
    with raises_code(StateError, "invalid_transition"):
        candidates.set_candidate_status(store, actor=ACTOR, code="hd1-b", status="candidate")
    refuted = candidates.set_candidate_status(
        store, actor=ACTOR, code="hd1-b", status="false-positive"
    )
    assert refuted["status"] == "false-positive"
    revived = candidates.set_candidate_status(store, actor=ACTOR, code="hd1-b", status="candidate")
    assert revived["status"] == "candidate"


def test_candidate_list_filters(store: Store) -> None:
    seed_candidate(store)
    make_candidate(store, "hd1-c", name="HD 1 c", discovery_method="radial-velocity")
    make_target(
        store,
        "other-1",
        name="Other",
        ra_deg=10.0,
        dec_deg=10.0,
        ra_sexagesimal=None,
        dec_sexagesimal=None,
        magnitude=None,
    )
    make_candidate(store, "other-b", target_code="other-1", name="Other b")
    rows, total = candidates.list_candidates(store)
    assert total == 3 and [row["code"] for row in rows] == ["hd1-b", "hd1-c", "other-b"]
    rows, total = candidates.list_candidates(store, target_code="hd1")
    assert total == 2
    rows, total = candidates.list_candidates(store, discovery_method="radial-velocity")
    assert [row["code"] for row in rows] == ["hd1-c"] and total == 1
    rows, total = candidates.list_candidates(store, Page(search="Other"))
    assert [row["code"] for row in rows] == ["other-b"]
    with raises_code(NotFoundError, "target_not_found"):
        candidates.list_candidates(store, target_code="ghost-1")
    with raises_code(NotFoundError, "candidate_not_found"):
        candidates.get_candidate(store, "ghost-b")


def test_ephemeris_centres_and_padding_hand_computed(store: Store) -> None:
    candidate = seed_candidate(
        store, period_uncertainty_micro_days=100, epoch_uncertainty_micro_days=500
    )
    assert ephemeris.centre_micro_days(candidate, 0) == EPOCH_MICRO
    assert ephemeris.centre_micro_days(candidate, -1) == EPOCH_MICRO - 2_500_000
    assert ephemeris.centre_micro_days(candidate, 2) == EPOCH_MICRO + 5_000_000
    assert ephemeris.padding_micro_days(candidate, 0) == 500
    assert ephemeris.padding_micro_days(candidate, 1) == 510
    assert ephemeris.padding_micro_days(candidate, -10) == 1119
    window = ephemeris.window_record(candidate, 0)
    assert window["centre_at"] == "2027-03-01T04:00:00.0288Z"
    assert window["ingress_at"] == "2027-03-01T02:30:00.0288Z"
    assert window["egress_at"] == "2027-03-01T05:30:00.0288Z"
    assert window["padding_milli_minutes"] == 720
    assert window["padded_ingress_at"] == "2027-03-01T02:29:16.8288Z"
    exact = ephemeris.window_record(
        {
            **candidate,
            "epoch_micro_days": EPOCH_MICRO - 166_667,
            "epoch_uncertainty_micro_days": 0,
            "period_uncertainty_micro_days": 0,
        },
        0,
    )
    assert exact["centre_at"] == "2027-03-01T00:00:00Z"
    assert exact["padding_micro_days"] == 0


def test_predict_transits_range_and_paging(store: Store) -> None:
    seed_candidate(store)
    payload = ephemeris.predict_transits(
        store, "hd1-b", from_date="2027-02-26", to_date="2027-03-06"
    )
    records = payload["records"]
    assert isinstance(records, list)
    assert [row["cycle"] for row in records] == [-1, 0, 1, 2]
    assert records[0]["centre_at"].startswith("2027-02-26T16:00:00")
    assert records[2]["centre_at"].startswith("2027-03-03T16:00:00")
    assert payload["total"] == 4 and payload["truncated"] is False and payload["ok"] is True
    page = ephemeris.predict_transits(
        store, "hd1-b", from_date="2027-02-26", to_date="2027-03-06", limit=2, offset=1
    )
    assert [row["cycle"] for row in page["records"]] == [0, 1]  # type: ignore[union-attr]
    assert page["truncated"] is True and page["ok"] is False
    empty = ephemeris.predict_transits(store, "hd1-b", from_date="2027-03-02", to_date="2027-03-02")
    assert empty["total"] == 0 and empty["records"] == []
    beyond = ephemeris.predict_transits(
        store, "hd1-b", from_date="2027-03-01", to_date="2027-03-01", offset=5
    )
    assert beyond["records"] == [] and beyond["total"] == 1


def test_predict_transits_refusals(store: Store) -> None:
    seed_candidate(store)
    with raises_code(ValidationError, "invalid_date_range"):
        ephemeris.predict_transits(store, "hd1-b", from_date="2027-03-06", to_date="2027-03-01")
    with raises_code(ValidationError, "range_too_large"):
        ephemeris.predict_transits(store, "hd1-b", from_date="2027-01-01", to_date="2038-01-01")
    with raises_code(NotFoundError, "candidate_not_found"):
        ephemeris.predict_transits(store, "ghost-b", from_date="2027-03-01", to_date="2027-03-02")
    with raises_code(ValidationError, "out_of_range"):
        ephemeris.predict_transits(
            store, "hd1-b", from_date="2027-03-01", to_date="2027-03-02", limit=0
        )


@pytest.mark.parametrize(
    ("micro", "expected"),
    [(2_440_587_500_000, "1970-01-01T00:00:00Z"), (2_451_545_000_000, "2000-01-01T12:00:00Z")],
)
def test_micro_day_instant_conversion(micro: int, expected: str) -> None:
    moment = ephemeris.micro_days_to_datetime(micro)
    assert ephemeris.format_instant(moment) == expected
    assert ephemeris.datetime_to_micro_days(moment) == micro
