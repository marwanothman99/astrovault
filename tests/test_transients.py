"""Transient events: exact positions, priority score, lifecycle."""

from astrovault.coordinates import SkyPosition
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
        "position": SkyPosition(ra_sexagesimal="06:00:00", dec_sexagesimal="+10:00:00"),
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
        store,
        actor=ACTOR,
        code="evt-1",
        classification="gamma-ray-burst",
        as_of=DISCOVERED,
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


def test_priority_score_component_boundaries() -> None:
    cases = [
        # magnitude_milli, uncertainty_tenths, age_minutes, expected parts
        (-5_000, 0, 0, (500, 300, 200, 1000)),
        (0, 1, 59, (500, 299, 200, 999)),
        (49, 9, 60, (499, 291, 199, 989)),
        (50, 10, 119, (499, 290, 199, 988)),
        (999, 25, 180, (480, 275, 197, 952)),
        (1_000, 33, 240, (480, 267, 196, 943)),
        (5_250, 47, 720, (395, 253, 188, 836)),
        (9_999, 64, 1_440, (300, 236, 176, 712)),
        (12_345, 88, 2_880, (253, 212, 152, 617)),
        (17_500, 125, 5_760, (150, 175, 104, 429)),
        (20_000, 200, 8_640, (100, 100, 56, 256)),
        (24_950, 299, 11_940, (1, 1, 1, 3)),
        (24_999, 300, 11_999, (0, 0, 1, 1)),
        (25_000, 301, 12_000, (0, 0, 0, 0)),
        (40_000, 108_000, 999_999, (0, 0, 0, 0)),
        (None, 0, 0, (100, 300, 200, 600)),
        (None, 150, 3_600, (100, 150, 140, 390)),
        (None, 300, 12_000, (100, 0, 0, 100)),
        (-30_000, 0, -1, (500, 300, 200, 1000)),
        (15_025, 51, 601, (199, 249, 190, 638)),
    ]
    for magnitude, uncertainty, age, expected in cases:
        parts = priority_components(
            magnitude_milli=magnitude,
            uncertainty_arcmin_tenths=uncertainty,
            age_minutes=age,
        )
        actual = (
            parts["magnitude_points"],
            parts["uncertainty_points"],
            parts["age_points"],
            parts["priority_score"],
        )
        assert actual == expected, (magnitude, uncertainty, age)


def test_event_sources_and_classifications_round_trip(store: Store) -> None:
    sources = [
        ("evt-gw", "gravitational-wave", "kilonova"),
        ("evt-grb", "gamma-ray-burst", "gamma-ray-burst"),
        ("evt-sn", "supernova", "supernova"),
        ("evt-ast", "asteroid", "asteroid"),
        ("evt-nu", "neutrino", "other"),
        ("evt-man", "manual", "variable-star"),
        ("evt-oth", "other", "comet"),
    ]
    for code, source, classification in sources:
        event = make_event(store, code, source=source, classification=classification)
        assert event["source"] == source
        assert event["classification"] == classification
        assert get_transient(store, code, as_of=DISCOVERED)["code"] == code
    for source in ("gravitational-wave", "gamma-ray-burst", "supernova", "asteroid"):
        rows, total = list_transients(store, source=source, as_of=DISCOVERED)
        assert total == 1 and rows[0]["source"] == source
    for classification in ("kilonova", "comet", "variable-star", "other"):
        rows, total = list_transients(store, classification=classification, as_of=DISCOVERED)
        assert total == 1 and rows[0]["classification"] == classification


def test_event_position_spellings_are_exact(store: Store) -> None:
    positions = [
        ("evt-p1", SkyPosition(ra_deg="0", dec_deg="0"), 0, 0, "00:00:00.00", "+00:00:00.0"),
        (
            "evt-p2",
            SkyPosition(ra_deg="359.999999", dec_deg="-89.999999"),
            1_295_999_996_400,
            -323_999_996_400,
            "00:00:00.00",  # centisecond display wraps at the RA seam
            "-90:00:00.0",  # decisecond display rounds to the pole
        ),
        (
            "evt-p3",
            SkyPosition(ra_sexagesimal="23:59:59.99", dec_sexagesimal="+89:59:59.9"),
            1_295_999_850_000,
            323_999_900_000,
            "23:59:59.99",
            "+89:59:59.9",
        ),
        (
            "evt-p4",
            SkyPosition(ra_microarcsec=1, dec_microarcsec=-1),
            1,
            -1,
            "00:00:00.00",
            "-00:00:00.0",  # sign survives decisecond rounding to zero
        ),
        (
            "evt-p5",
            SkyPosition(ra_deg=180, dec_deg=-45),
            648_000_000_000,
            -162_000_000_000,
            "12:00:00.00",
            "-45:00:00.0",
        ),
        (
            "evt-p6",
            SkyPosition(ra_sexagesimal="00:00:00.01", dec_sexagesimal="-00:00:00.1"),
            150_000,
            -100_000,
            "00:00:00.01",
            "-00:00:00.1",
        ),
    ]
    for code, position, ra, dec, ra_text, dec_text in positions:
        event = make_event(store, code, position=position)
        assert event["ra_microarcsec"] == ra, code
        assert event["dec_microarcsec"] == dec, code
        assert event["ra_sexagesimal"] == ra_text, code
        assert event["dec_sexagesimal"] == dec_text, code


def test_event_magnitude_and_uncertainty_spellings(store: Store) -> None:
    spellings = [
        ("evt-m1", {"magnitude": "-1.25"}, -1_250, "-1.25"),
        ("evt-m2", {"magnitude": "0.001"}, 1, "0.001"),
        ("evt-m3", {"magnitude": 18}, 18_000, "18"),
        ("evt-m4", {"magnitude": None, "magnitude_milli": -30_000}, -30_000, "-30"),
        ("evt-m5", {"magnitude": None, "magnitude_milli": 40_000}, 40_000, "40"),
    ]
    for code, overrides, milli, text in spellings:
        event = make_event(store, code, **overrides)
        assert event["magnitude_milli"] == milli, code
        assert event["magnitude"] == text, code
    uncertainties = [
        ("evt-u1", {"uncertainty_arcmin": "0.1"}, 1, "0.1"),
        ("evt-u2", {"uncertainty_arcmin": 12}, 120, "12"),
        (
            "evt-u3",
            {"uncertainty_arcmin": None, "uncertainty_arcmin_tenths": 108_000},
            108_000,
            "10800",
        ),
        ("evt-u4", {"uncertainty_arcmin": "1800.0"}, 18_000, "1800"),
    ]
    for code, overrides, tenths, text in uncertainties:
        event = make_event(store, code, **overrides)
        assert event["uncertainty_arcmin_tenths"] == tenths, code
        assert event["uncertainty_arcmin"] == text, code
