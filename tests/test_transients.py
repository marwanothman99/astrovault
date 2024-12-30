"""Transient events: exact positions, priority score, lifecycle."""


from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.registry_common import Page
from astrovault.store import Store
from astrovault.transients import (
    classify_transient,
    create_transient,
    get_transient,
    list_transients,
    priority_components,
    set_transient_status,
    transient_score,
)
from tests.conftest import ACTOR, call_with, raises_code

DISCOVERED = "2027-03-01T20:00:00Z"


def make_event(store: Store, code: str = "evt-1", **overrides: object) -> dict:
    defaults: dict[str, object] = {
        "code": code,
        "source": "gamma-ray-burst",
        "discovered_at": DISCOVERED,
        "ra_sexagesimal": "06:00:00",
        "dec_sexagesimal": "+10:00:00",
        "magnitude": "15",
        "uncertainty_arcmin": "5.0",
    }
    return call_with(store, create_transient, defaults, overrides)


def test_priority_score_hand_computed() -> None:
    # Documented example: mag 15 -> 200, 5.0' -> 250, 10h -> 190.
    parts = priority_components(
        magnitude_milli=15_000, uncertainty_arcmin_tenths=50, age_minutes=600
    )
    assert parts == {
        "magnitude_points": 200,
        "uncertainty_points": 250,
        "age_points": 190,
        "priority_score": 640,
    }
    # Bright, pinpoint, fresh: the 1000 ceiling.
    assert (
        priority_components(magnitude_milli=0, uncertainty_arcmin_tenths=0, age_minutes=0)[
            "priority_score"
        ]
        == 1000
    )
    # Faint, diffuse, old: the 0 floor.
    assert (
        priority_components(
            magnitude_milli=25_000, uncertainty_arcmin_tenths=300, age_minutes=200 * 60
        )["priority_score"]
        == 0
    )
    # Unknown magnitude is a neutral 100; future age clamps to fresh.
    parts = priority_components(
        magnitude_milli=None, uncertainty_arcmin_tenths=100, age_minutes=-500
    )
    assert parts["magnitude_points"] == 100
    assert parts["uncertainty_points"] == 200
    assert parts["age_points"] == 200


def test_event_creation_exact_units_and_score(store: Store) -> None:
    event = make_event(store)
    assert event["status"] == "new" and event["classification"] == "unclassified"
    assert event["ra_microarcsec"] == 324_000_000_000  # 6h = 90 degrees
    assert event["dec_microarcsec"] == 36_000_000_000
    assert event["magnitude_milli"] == 15_000 and event["magnitude"] == "15"
    assert event["uncertainty_arcmin_tenths"] == 50
    assert event["uncertainty_arcmin"] == "5"
    # Scored at discovery: age 0 -> 200 + 250 + 200.
    assert event["priority_score"] == 650
    later = get_transient(store, "evt-1", as_of="2027-03-02T06:00:00Z")
    assert later["age_minutes"] == 600 and later["priority_score"] == 640
    score = transient_score(store, "evt-1", as_of="2027-03-02T06:00:00Z")
    assert score["priority_score"] == 640 and score["age_points"] == 190
    with raises_code(ConflictError, "transient_event_exists"):
        make_event(store)
    with raises_code(NotFoundError, "transient_event_not_found"):
        get_transient(store, "nowhere")


def test_event_unknown_magnitude_and_validation(store: Store) -> None:
    event = make_event(store, "evt-unknown", magnitude=None, uncertainty_arcmin=None)
    assert event["magnitude_milli"] is None and event["magnitude"] is None
    assert event["uncertainty_arcmin_tenths"] == 0
    assert event["magnitude_points"] == 100
    with raises_code(ValidationError, "invalid_choice"):
        make_event(store, "evt-x", source="comet-shower")
    with raises_code(ValidationError, "fractional_milli"):
        make_event(store, "evt-x", magnitude="15.0001")
    with raises_code(ValidationError, "ambiguous_quantity"):
        make_event(store, "evt-x", magnitude_milli=15_000)
    with raises_code(ValidationError, "out_of_range"):
        make_event(store, "evt-x", uncertainty_arcmin="20000")
    exact = make_event(
        store,
        "evt-exact",
        magnitude=None,
        magnitude_milli=12_500,
        uncertainty_arcmin=None,
        uncertainty_arcmin_tenths=25,
        classification="kilonova",
    )
    assert exact["magnitude"] == "12.5" and exact["classification"] == "kilonova"


def test_event_lifecycle_and_classification(store: Store) -> None:
    make_event(store)
    classified = classify_transient(
        store, actor=ACTOR, code="evt-1", classification="gamma-ray-burst", as_of=DISCOVERED
    )
    assert classified["classification"] == "gamma-ray-burst"
    with raises_code(StateError, "already_in_state"):
        classify_transient(store, actor=ACTOR, code="evt-1", classification="gamma-ray-burst")
    for status in ("triaged", "following", "triaged", "following", "closed"):
        row = set_transient_status(store, actor=ACTOR, code="evt-1", status=status)
        assert row["status"] == status
    with raises_code(StateError, "invalid_transition"):
        set_transient_status(store, actor=ACTOR, code="evt-1", status="triaged")
    with raises_code(StateError, "transient_event_closed"):
        classify_transient(store, actor=ACTOR, code="evt-1", classification="supernova")
    make_event(store, "evt-2", source="manual")
    set_transient_status(store, actor=ACTOR, code="evt-2", status="rejected")
    rows, total = list_transients(store, Page(status="rejected"), as_of=DISCOVERED)
    assert total == 1 and rows[0]["code"] == "evt-2"
    rows, total = list_transients(store, source="gamma-ray-burst", as_of=DISCOVERED)
    assert total == 1 and rows[0]["priority_score"] == 650
    rows, total = list_transients(store, classification="gamma-ray-burst", as_of=DISCOVERED)
    assert total == 1
