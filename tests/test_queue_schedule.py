"""Queue scheduler: ordering, exclusion reasons, apply and conflicts."""

from datetime import datetime, timezone

from astrovault import astro, constraints
from astrovault.errors import ConflictError, NotFoundError, ValidationError
from astrovault.queue_candidates import parse_candidate_spec
from astrovault.queue_schedule import apply_schedule, suggest_schedule
from astrovault.run_targets import add_run_target, list_run_targets
from astrovault.sites import create_site
from astrovault.store import Store
from astrovault.targets import create_target, set_target_status
from astrovault.telescopes import create_telescope
from tests.conftest import ACTOR, raises_code
from tests.test_runs import book, seed_network, seed_second_telescope

DATE = "2027-03-01"  # night of 2027-03-01/02 at cerro-alto


def _target(store: Store, code: str, transit_hour: int, dec: float = -30.2) -> None:
    ra = astro.lst_degrees(datetime(2027, 3, 2, transit_hour, tzinfo=timezone.utc), -70.7)
    create_target(
        store, actor=ACTOR, code=code, name=code, object_type="star", ra_deg=ra, dec_deg=dec
    )


def _suggest(store: Store, allocation_id: int, candidates: list[str]) -> dict:
    return suggest_schedule(
        store,
        telescope_code="tel-1",
        on_date=DATE,
        allocation_id=allocation_id,
        candidates=candidates,
    )


def test_parse_candidate_spec() -> None:
    assert parse_candidate_spec("m31:90") == ("m31", 90, "normal")
    assert parse_candidate_spec("m31:90:high") == ("m31", 90, "high")
    for bad, code in (
        ("m31", "invalid_candidate"),
        ("m31:abc", "invalid_candidate"),
        ("m31:10:high:extra", "invalid_candidate"),
        ("m31:0", "out_of_range"),
        ("m31:10:urgent", "invalid_choice"),
    ):
        with raises_code(ValidationError, code, 2):
            parse_candidate_spec(bad)


def test_suggest_orders_by_sky_and_priority(store: Store) -> None:
    allocation_id = seed_network(store)
    _target(store, "early-1", 2)
    _target(store, "late-1", 7)
    create_target(
        store,
        actor=ACTOR,
        code="north-1",
        name="North",
        object_type="star",
        ra_deg=10.0,
        dec_deg=85.0,
    )
    plan = _suggest(store, allocation_id, ["late-1:60", "early-1:60", "north-1:30"])
    assert [b["target_code"] for b in plan["blocks"]] == ["early-1", "late-1"]  # type: ignore[union-attr]
    assert plan["scheduled_minutes"] == 120
    assert plan["applied"] is False
    first = plan["blocks"][0]  # type: ignore[index]
    assert first["sequence"] == 1 and first["proposal_code"] == "prop-1"
    assert first["score"]["priority"] == 30.0
    assert first["score"]["total"] > first["score"]["priority"]
    assert first["airmass_at_midpoint"] < 1.1
    unscheduled = plan["unscheduled"]  # type: ignore[assignment]
    assert len(unscheduled) == 1
    assert unscheduled[0]["target_code"] == "north-1"
    assert unscheduled[0]["reason"] == "never_visible"
    # Suggesting wrote nothing.
    assert store.query_one("SELECT COUNT(*) AS n FROM observing_runs")["n"] == 0  # type: ignore[index]


def test_suggest_priority_beats_altitude_tie(store: Store) -> None:
    allocation_id = seed_network(store)
    _target(store, "aaa-low", 3)
    _target(store, "zzz-critical", 3)
    plan = _suggest(store, allocation_id, ["aaa-low:30:low", "zzz-critical:30:critical"])
    assert [b["target_code"] for b in plan["blocks"]] == ["zzz-critical", "aaa-low"]  # type: ignore[union-attr]
    assert plan["blocks"][0]["score"]["priority"] == 100.0  # type: ignore[index]


def test_suggest_moon_constraint_exclusion(store: Store) -> None:
    allocation_id = seed_network(store)
    _target(store, "early-1", 2)
    constraints.set_proposal_constraints(
        store, actor=ACTOR, proposal_code="prop-1", max_moon_illumination_percent=0
    )
    plan = _suggest(store, allocation_id, ["early-1:60"])
    assert plan["blocks"] == []
    assert plan["unscheduled"][0]["reason"] == "moon_illumination"  # type: ignore[index]


def test_suggest_insufficient_dark_time(store: Store) -> None:
    allocation_id = seed_network(store)
    _target(store, "early-1", 2)
    # A 12-hour block cannot fit the astronomical night.
    plan = _suggest(store, allocation_id, ["early-1:720"])
    assert plan["blocks"] == []
    assert plan["unscheduled"][0]["reason"] == "insufficient_dark_time"  # type: ignore[index]


def test_suggest_displaced_candidate_reason(store: Store) -> None:
    allocation_id = seed_network(store)
    _target(store, "only-1", 3)
    _target(store, "only-2", 3)
    # Each wants 400 minutes; the night fits one, the other is displaced.
    plan = _suggest(store, allocation_id, ["only-1:400:critical", "only-2:400:low"])
    assert len(plan["blocks"]) == 1  # type: ignore[arg-type]
    assert plan["unscheduled"][0]["reason"] == "insufficient_dark_time"  # type: ignore[index]


def test_suggest_constraint_violation_reason(store: Store) -> None:
    allocation_id = seed_network(store)
    _target(store, "early-1", 2)
    # Moon separation floor of 179 degrees is unsatisfiable in practice.
    constraints.set_proposal_constraints(
        store, actor=ACTOR, proposal_code="prop-1", min_moon_separation_deg="179"
    )
    plan = _suggest(store, allocation_id, ["early-1:60"])
    assert plan["blocks"] == []
    assert plan["unscheduled"][0]["reason"] == "constraint_violation"  # type: ignore[index]
    assert "moon_separation_below_minimum" in plan["unscheduled"][0]["detail"]  # type: ignore[index]


def test_suggest_no_dark_time_polar_day(store: Store) -> None:
    seed_network(store)
    create_site(
        store,
        actor=ACTOR,
        code="pole",
        name="Pole",
        latitude_deg=90.0,
        longitude_deg=0.0,
        elevation_m=0.0,
    )
    create_telescope(
        store,
        actor=ACTOR,
        code="tel-pole",
        site_code="pole",
        name="Polar",
        aperture_m=1.0,
        focal_ratio=8.0,
        mount_type="equatorial",
    )
    _target(store, "early-1", 2)
    plan = suggest_schedule(
        store, telescope_code="tel-pole", on_date="2027-06-21", candidates=["early-1:60"]
    )
    assert plan["blocks"] == []
    assert plan["unscheduled"][0]["reason"] == "no_dark_time"  # type: ignore[index]


def test_suggest_validation(store: Store) -> None:
    allocation_id = seed_network(store)
    _target(store, "early-1", 2)
    with raises_code(ValidationError, "duplicate_candidate", 2):
        _suggest(store, allocation_id, ["early-1:30", "early-1:30"])
    with raises_code(NotFoundError, "target_not_found", 1):
        _suggest(store, allocation_id, ["ghost-1:30"])
    set_target_status(store, actor=ACTOR, code="early-1", status="retired")
    with raises_code(ConflictError, "target_retired", 1):
        _suggest(store, allocation_id, ["early-1:30"])
    other = seed_second_telescope(store)
    with raises_code(ConflictError, "allocation_telescope_mismatch", 1):
        suggest_schedule(
            store,
            telescope_code="tel-1",
            on_date=DATE,
            allocation_id=other,
            candidates=["early-1:30"],
        )
    with raises_code(NotFoundError, "telescope_not_found", 1):
        suggest_schedule(store, telescope_code="ghost", on_date=DATE, candidates=[])


def test_suggest_derived_candidates_from_plans(store: Store) -> None:
    allocation_id = seed_network(store)
    book(store, allocation_id, starts_at="2027-03-05T02:00:00Z", ends_at="2027-03-05T05:00:00Z")
    _target(store, "early-1", 2)
    add_run_target(
        store,
        actor=ACTOR,
        run_code="run-1",
        target_code="early-1",
        sequence=1,
        planned_minutes=45,
        priority="high",
    )
    plan = suggest_schedule(
        store, telescope_code="tel-1", on_date=DATE, allocation_id=allocation_id
    )
    assert plan["candidate_count"] == 1
    assert plan["blocks"][0]["target_code"] == "early-1"  # type: ignore[index]
    assert plan["blocks"][0]["planned_minutes"] == 45  # type: ignore[index]
    assert plan["blocks"][0]["priority"] == "high"  # type: ignore[index]


def test_apply_creates_run_and_plan(store: Store) -> None:
    allocation_id = seed_network(store)
    _target(store, "early-1", 2)
    _target(store, "late-1", 7)
    plan = apply_schedule(
        store,
        actor=ACTOR,
        run_code="queue-1",
        telescope_code="tel-1",
        on_date=DATE,
        allocation_id=allocation_id,
        observer_code="pi-1",
        instrument_code="cam-1",
        candidates=["early-1:60", "late-1:60"],
    )
    assert plan["applied"] is True
    run = plan["run"]  # type: ignore[assignment]
    assert run["code"] == "queue-1" and run["status"] == "scheduled"
    assert run["starts_at"] == plan["blocks"][0]["starts_at"]  # type: ignore[index]
    rows, total = list_run_targets(store, "queue-1")
    assert total == 2
    assert [row["target_code"] for row in rows] == ["early-1", "late-1"]
    audit = store.query("SELECT action FROM audit_log WHERE action = 'schedule.apply'")
    assert len(audit) == 1


def test_apply_conflict_refused_atomically(store: Store) -> None:
    allocation_id = seed_network(store)
    _target(store, "early-1", 2)
    apply_schedule(
        store,
        actor=ACTOR,
        run_code="queue-1",
        telescope_code="tel-1",
        on_date=DATE,
        allocation_id=allocation_id,
        observer_code="pi-1",
        candidates=["early-1:60"],
    )
    # Same night again: the telescope slot is taken, whole apply refuses.
    with raises_code(ConflictError, "telescope_overlap", 1):
        apply_schedule(
            store,
            actor=ACTOR,
            run_code="queue-2",
            telescope_code="tel-1",
            on_date=DATE,
            allocation_id=allocation_id,
            observer_code="pi-1",
            candidates=["early-1:60"],
        )
    assert store.exists("observing_runs", "queue-2") is False


def test_apply_nothing_schedulable(store: Store) -> None:
    allocation_id = seed_network(store)
    create_target(
        store,
        actor=ACTOR,
        code="north-1",
        name="North",
        object_type="star",
        ra_deg=10.0,
        dec_deg=85.0,
    )
    with raises_code(ConflictError, "no_schedulable_blocks", 1):
        apply_schedule(
            store,
            actor=ACTOR,
            run_code="queue-1",
            telescope_code="tel-1",
            on_date=DATE,
            allocation_id=allocation_id,
            observer_code="pi-1",
            candidates=["north-1:30"],
        )
    assert store.exists("observing_runs", "queue-1") is False
