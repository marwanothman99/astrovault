"""Survey fields, cadence programs, visit generation, and compliance."""

import pytest

from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.instrument_configs import create_config
from astrovault.instruments import create_instrument
from astrovault.maintenance import create_maintenance_window
from astrovault.safety_common import AssetScope
from astrovault.store import Store
from astrovault.survey_fields import (
    create_survey_field,
    get_survey_field,
    list_survey_fields,
    set_survey_field_status,
)
from astrovault.survey_generation import generate_visits
from astrovault.survey_programs import (
    create_survey_program,
    get_survey_program,
    list_survey_programs,
    set_survey_program_status,
)
from astrovault.survey_visits import compliance_report, get_visit, list_visits, set_visit_status
from tests.conftest import ACTOR, call_with, raises_code
from tests.test_maintenance import seed_assets
from tests.test_runs import book, seed_network


def make_field(store: Store, code: str = "field-1", **overrides: object) -> dict:
    defaults: dict[str, object] = {
        "code": code,
        "name": "Deep Field One",
        "ra_sexagesimal": "12:00:00",
        "dec_sexagesimal": "-30:00:00",
        "radius_arcmin": "30.5",
        "priority": 2,
    }
    return call_with(store, create_survey_field, defaults, overrides)


def make_program(store: Store, code: str = "survey-1", **overrides: object) -> dict:
    defaults: dict[str, object] = {
        "code": code,
        "field_code": "field-1",
        "telescope_code": "tel-1",
        "instrument_code": "cam-1",
        "cadence_hours": 24,
        "visits_planned": 5,
        "visit_minutes": 60,
        "starts_on": "2027-03-01",
        "ends_on": "2027-03-10",
    }
    return call_with(store, create_survey_program, defaults, overrides)


@pytest.fixture()
def survey_store(store: Store) -> Store:
    seed_assets(store)
    make_field(store)
    return store


def test_field_exact_coordinates_and_listing(survey_store: Store) -> None:
    field = get_survey_field(survey_store, "field-1")
    # 12h = 180 degrees; -30 degrees; both exact micro-arcseconds.
    assert field["ra_microarcsec"] == 648_000_000_000
    assert field["dec_microarcsec"] == -108_000_000_000
    assert field["ra_deg"] == "180" and field["dec_deg"] == "-30"
    assert field["ra_sexagesimal"] == "12:00:00.00"
    assert field["dec_sexagesimal"] == "-30:00:00.0"
    assert field["radius_arcmin_tenths"] == 305 and field["radius_arcmin"] == "30.5"
    decimal = make_field(
        survey_store,
        "field-2",
        ra_sexagesimal=None,
        dec_sexagesimal=None,
        ra_deg="10.5",
        dec_deg="-0.25",
        radius_arcmin=None,
        radius_arcmin_tenths=100,
    )
    assert decimal["ra_microarcsec"] == 37_800_000_000
    assert decimal["dec_microarcsec"] == -900_000_000
    rows, total = list_survey_fields(
        survey_store,
    )
    assert total == 2 and rows[0]["code"] == "field-1"
    with raises_code(ConflictError, "survey_field_exists"):
        make_field(survey_store)
    with raises_code(NotFoundError, "survey_field_not_found"):
        get_survey_field(survey_store, "nowhere")


def test_field_coordinate_spelling_rules(survey_store: Store) -> None:
    with raises_code(ValidationError, "ambiguous_coordinate"):
        make_field(survey_store, "f-x", ra_deg="10")
    with raises_code(ValidationError, "coordinate_required"):
        make_field(survey_store, "f-x", ra_sexagesimal=None)
    with raises_code(ValidationError, "out_of_range"):
        make_field(survey_store, "f-x", ra_sexagesimal=None, ra_deg="360")
    with raises_code(ValidationError, "out_of_range"):
        make_field(survey_store, "f-x", dec_sexagesimal=None, dec_microarcsec=324_000_000_001)
    with raises_code(ValidationError, "fractional_tenths"):
        make_field(survey_store, "f-x", radius_arcmin="1.25")
    with raises_code(ValidationError, "out_of_range"):
        make_field(survey_store, "f-x", priority=6)


def test_field_completion_guard(survey_store: Store) -> None:
    make_program(survey_store)
    with raises_code(ConflictError, "survey_field_in_use"):
        set_survey_field_status(survey_store, actor=ACTOR, code="field-1", status="completed")
    paused = set_survey_field_status(survey_store, actor=ACTOR, code="field-1", status="paused")
    assert paused["status"] == "paused"
    # A paused field's program cannot activate.
    with raises_code(StateError, "survey_field_not_active"):
        set_survey_program_status(survey_store, actor=ACTOR, code="survey-1", status="active")
    set_survey_field_status(survey_store, actor=ACTOR, code="field-1", status="active")
    set_survey_program_status(survey_store, actor=ACTOR, code="survey-1", status="cancelled")
    done = set_survey_field_status(survey_store, actor=ACTOR, code="field-1", status="completed")
    assert done["status"] == "completed"
    with raises_code(StateError, "survey_field_completed"):
        make_program(survey_store, "survey-2")


def test_program_creation_rules(survey_store: Store) -> None:
    program = make_program(survey_store)
    assert program["status"] == "draft" and program["window_days"] == 10
    assert program["cadence_minutes"] == 1440
    assert get_survey_program(survey_store, "survey-1")["field_code"] == "field-1"
    rows, total = list_survey_programs(survey_store, field_code="field-1")
    assert total == 1
    with raises_code(NotFoundError, "survey_field_not_found"):
        list_survey_programs(survey_store, field_code="ghost")
    with raises_code(ValidationError, "invalid_date_range"):
        make_program(survey_store, "s-x", starts_on="2027-03-10", ends_on="2027-03-01")
    with raises_code(ValidationError, "config_without_instrument"):
        make_program(survey_store, "s-x", instrument_code=None, config_code="cfg-1")
    create_instrument(survey_store, actor=ACTOR, code="cam-2", name="Two", kind="imager")
    with raises_code(ConflictError, "instrument_not_mounted"):
        make_program(survey_store, "s-x", instrument_code="cam-2")
    create_config(
        survey_store,
        actor=ACTOR,
        code="cfg-2",
        instrument_code="cam-2",
        name="other",
        kind="imaging",
    )
    with raises_code(ConflictError, "config_instrument_mismatch"):
        make_program(survey_store, "s-x", config_code="cfg-2")
    create_config(
        survey_store,
        actor=ACTOR,
        code="cfg-1",
        instrument_code="cam-1",
        name="deep",
        kind="imaging",
    )
    with_config = make_program(survey_store, "survey-2", config_code="cfg-1")
    assert with_config["config_code"] == "cfg-1"
    rows, total = list_survey_programs(survey_store, config_code="cfg-1")
    assert total == 1 and rows[0]["code"] == "survey-2"


def test_generate_visits_idempotent_and_anchored(survey_store: Store) -> None:
    make_program(survey_store)
    first = generate_visits(
        survey_store, actor=ACTOR, code="survey-1", starts_at="2027-03-01T20:00:00Z"
    )
    assert first["created_count"] == 5 and first["conflict_count"] == 0
    assert [c["scheduled_at"] for c in first["created"]] == [  # type: ignore[union-attr]
        f"2027-03-0{day}T20:00:00Z" for day in range(1, 6)
    ]
    assert get_survey_program(survey_store, "survey-1")["schedule_anchor_at"] == (
        "2027-03-01T20:00:00Z"
    )
    again = generate_visits(
        survey_store, actor=ACTOR, code="survey-1", starts_at="2027-03-01T20:00:00Z"
    )
    assert again["created_count"] == 0 and again["skipped_count"] == 5
    # Extending on the grid creates only the new slots.
    extended = generate_visits(
        survey_store, actor=ACTOR, code="survey-1", starts_at="2027-03-06T20:00:00Z", count=2
    )
    assert extended["created_count"] == 2
    with raises_code(ValidationError, "schedule_anchor_mismatch"):
        generate_visits(
            survey_store, actor=ACTOR, code="survey-1", starts_at="2027-03-07T21:00:00Z", count=1
        )
    rows, total = list_visits(survey_store, program_code="survey-1")
    assert total == 7 and rows[0]["status"] == "scheduled"
    with raises_code(NotFoundError, "survey_program_not_found"):
        list_visits(survey_store, program_code="ghost")


def test_generate_visits_maintenance_and_window_conflicts(survey_store: Store) -> None:
    make_program(survey_store, visits_planned=4)
    create_maintenance_window(
        survey_store,
        actor=ACTOR,
        code="maint-1",
        scope=AssetScope("telescope", "tel-1"),
        kind="preventive",
        starts_at="2027-03-03T00:00:00Z",
        ends_at="2027-03-04T00:00:00Z",
    )
    result = generate_visits(
        survey_store, actor=ACTOR, code="survey-1", starts_at="2027-03-02T20:00:00Z"
    )
    # Slots Mar 2,3,4,5 20:00; the Mar 3 slot overlaps maintenance.
    assert result["created_count"] == 3 and result["conflict_count"] == 1
    conflict = result["conflicts"][0]  # type: ignore[index]
    assert conflict["reason"] == "maintenance_window"
    assert conflict["maintenance_window_code"] == "maint-1"
    assert conflict["scheduled_at"] == "2027-03-03T20:00:00Z"
    # A slot past ends_on is a listed conflict, not a silent skip.
    late = generate_visits(
        survey_store, actor=ACTOR, code="survey-1", starts_at="2027-03-10T20:00:00Z", count=2
    )
    assert late["created_count"] == 1 and late["conflict_count"] == 1
    assert late["conflicts"][0]["reason"] == "outside_program_window"  # type: ignore[index]
    set_survey_program_status(survey_store, actor=ACTOR, code="survey-1", status="active")
    set_survey_program_status(survey_store, actor=ACTOR, code="survey-1", status="paused")
    with raises_code(StateError, "survey_program_not_generating"):
        generate_visits(
            survey_store, actor=ACTOR, code="survey-1", starts_at="2027-03-06T20:00:00Z", count=1
        )


def test_visit_lifecycle_and_run_link(store: Store) -> None:
    allocation_id = seed_network(store)
    make_field(store)
    make_program(store)
    generate_visits(store, actor=ACTOR, code="survey-1", starts_at="2027-03-01T20:00:00Z", count=3)
    rows, _ = list_visits(store, program_code="survey-1")
    first, second, third = (int(row["id"]) for row in rows)
    book(store, allocation_id)  # run-1 Mar 1 20:00-23:00 on tel-1
    done = set_visit_status(
        store, actor=ACTOR, visit_id=first, status="completed", run_code="run-1"
    )
    assert done["actual_at"] == "2027-03-01T20:00:00Z" and done["run_code"] == "run-1"
    assert get_visit(store, first)["status"] == "completed"
    with raises_code(StateError, "invalid_transition"):
        set_visit_status(store, actor=ACTOR, visit_id=first, status="missed")
    missed = set_visit_status(store, actor=ACTOR, visit_id=second, status="missed")
    assert missed["actual_at"] is None
    retried = set_visit_status(store, actor=ACTOR, visit_id=second, status="scheduled")
    assert retried["status"] == "scheduled"
    lost = set_visit_status(
        store,
        actor=ACTOR,
        visit_id=third,
        status="weather-lost",
        actual_at="2027-03-03T20:30:00Z",
    )
    assert lost["actual_at"] == "2027-03-03T20:30:00Z"
    with raises_code(NotFoundError, "survey_visit_not_found"):
        get_visit(store, 9999)


def test_compliance_expected_gaps_and_bps(survey_store: Store) -> None:
    make_program(survey_store, cadence_hours=24, visits_planned=5)
    generate_visits(survey_store, actor=ACTOR, code="survey-1", starts_at="2027-03-01T20:00:00Z")
    rows, _ = list_visits(survey_store, program_code="survey-1")
    ids = [int(row["id"]) for row in rows]
    # Complete Mar 1, Mar 2, Mar 5: intervals 24h (ok) and 72h (gap,
    # 2*4320 > 3*1440). Mar 3 missed, Mar 4 weather-lost.
    for visit_id in (ids[0], ids[1], ids[4]):
        set_visit_status(survey_store, actor=ACTOR, visit_id=visit_id, status="completed")
    set_visit_status(survey_store, actor=ACTOR, visit_id=ids[2], status="missed")
    set_visit_status(survey_store, actor=ACTOR, visit_id=ids[3], status="weather-lost")
    report = compliance_report(survey_store, "survey-1")
    assert report["expected_visits"] == 5
    assert report["completed_visits"] == 3
    assert report["missed_visits"] == 1 and report["weather_lost_visits"] == 1
    assert report["completion_bps"] == 6000 and report["deficit_visits"] == 2
    assert report["gap_count"] == 1 and report["compliant"] is False
    gap = report["gaps"][0]  # type: ignore[index]
    assert gap["interval_minutes"] == 4320 and gap["cadence_minutes"] == 1440
    # A narrower window re-derives expectation from the anchor grid.
    narrow = compliance_report(
        survey_store, "survey-1", from_date="2027-03-01", to_date="2027-03-02"
    )
    assert narrow["expected_visits"] == 2 and narrow["completed_visits"] == 2
    assert narrow["completion_bps"] == 10_000 and narrow["compliant"] is True


def test_compliance_gap_exactly_one_and_half_cadences(survey_store: Store) -> None:
    make_program(survey_store, cadence_hours=48, visits_planned=3)
    generate_visits(survey_store, actor=ACTOR, code="survey-1", starts_at="2027-03-01T20:00:00Z")
    rows, _ = list_visits(survey_store, program_code="survey-1")
    ids = [int(row["id"]) for row in rows]
    # Actuals exactly 72h apart = 1.5 * 48h cadence: compliant, no gap.
    set_visit_status(
        survey_store,
        actor=ACTOR,
        visit_id=ids[0],
        status="completed",
        actual_at="2027-03-01T20:00:00Z",
    )
    set_visit_status(
        survey_store,
        actor=ACTOR,
        visit_id=ids[1],
        status="completed",
        actual_at="2027-03-04T20:00:00Z",
    )
    report = compliance_report(survey_store, "survey-1")
    assert report["gap_count"] == 0
    # One minute later would be a gap (exact integer compare).
    set_visit_status(
        survey_store,
        actor=ACTOR,
        visit_id=ids[2],
        status="completed",
        actual_at="2027-03-07T20:01:00Z",
    )
    report = compliance_report(survey_store, "survey-1")
    assert report["gap_count"] == 1
    assert report["gaps"][0]["interval_minutes"] == 4321  # type: ignore[index]


def test_program_retired_config_and_visit_run_mismatch(store: Store) -> None:
    from astrovault.config_activation import retire_config
    from astrovault.run_lifecycle import cancel_run
    from tests.test_runs import seed_second_telescope

    allocation_id = seed_network(store)
    make_field(store)
    create_config(
        store, actor=ACTOR, code="cfg-1", instrument_code="cam-1", name="deep", kind="imaging"
    )
    retire_config(store, actor=ACTOR, code="cfg-1")
    with raises_code(StateError, "config_retired"):
        make_program(store, "s-retired", config_code="cfg-1")
    with raises_code(ValidationError, "invalid_integer"):
        make_field(store, "f-bad", ra_sexagesimal=None, ra_microarcsec="180")  # type: ignore[arg-type]
    make_program(store)
    generate_visits(store, actor=ACTOR, code="survey-1", starts_at="2027-03-01T20:00:00Z", count=2)
    rows, _ = list_visits(store, program_code="survey-1")
    first, second = (int(row["id"]) for row in rows)
    allocation_two = seed_second_telescope(store)
    book(
        store,
        allocation_two,
        code="run-other",
        telescope_code="tel-2",
        instrument_code=None,
        observer_code="co-1",
    )
    with raises_code(ConflictError, "visit_run_telescope_mismatch"):
        set_visit_status(
            store, actor=ACTOR, visit_id=first, status="completed", run_code="run-other"
        )
    book(store, allocation_id)
    cancel_run(store, actor=ACTOR, code="run-1")
    with raises_code(ConflictError, "visit_run_not_executed"):
        set_visit_status(store, actor=ACTOR, visit_id=second, status="completed", run_code="run-1")
