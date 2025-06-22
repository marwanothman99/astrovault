"""Mirror events and cleanings: lifecycle transitions and caps.

The full-lifecycle test installs, cleans, inspects, removes,
recoats as dielectric, and reinstalls one primary, then reads the
seven-event log newest first. Its inspection variance is
hand-computed: aluminium at 9200 bps coated 2027-01-15 predicts
9162 bps on 2027-03-02 (one month plus 15/28 of the next at
25 bps per month, loss floored to 38), so a 9140 measurement is
22 bps below prediction. Twelve months after the dielectric
recoat at 9900 bps the prediction is 9840 bps.
"""

from astrovault import cleanings, mirror_events, mirrors
from astrovault.errors import ConflictError, StateError, ValidationError
from astrovault.store import Store
from tests import conftest as cf
from tests.conftest import ACTOR, raises_code
from tests.test_mirrors import make_mirror


def event(store: Store, verb: str, at: str, code: str = "m1-primary", **kwargs: object) -> dict:
    fields = {"actor": ACTOR, "code": code, "event": verb, "at": at, **kwargs}
    return mirror_events.record_mirror_event(store, **fields)  # type: ignore[arg-type]


def test_install_uniqueness_per_telescope_role(site_store: Store) -> None:
    make_mirror(site_store)
    make_mirror(site_store, "m1-spare")
    make_mirror(site_store, "m2-secondary", role="secondary", diameter_m="0.45")
    installed = event(site_store, "install", "2027-02-01T10:00:00Z")
    assert installed["mirror_status"] == "installed"
    # A second primary for the same telescope conflicts, naming holder.
    with raises_code(ConflictError, "mirror_role_occupied", exit_code=1):
        event(site_store, "install", "2027-02-01T11:00:00Z", code="m1-spare")
    # A different role seats fine beside it.
    event(site_store, "install", "2027-02-01T11:00:00Z", code="m2-secondary")
    with raises_code(StateError, "mirror_already_installed"):
        event(site_store, "install", "2027-02-01T12:00:00Z")
    with raises_code(StateError, "mirror_installed"):
        mirrors.retire_mirror(site_store, actor=ACTOR, code="m1-primary")
    removed = event(site_store, "remove", "2027-02-02T10:00:00Z")
    assert removed["mirror_status"] == "stored"
    event(site_store, "install", "2027-02-02T11:00:00Z", code="m1-spare")
    with raises_code(StateError, "mirror_not_installed"):
        event(site_store, "remove", "2027-02-02T12:00:00Z")
    rows, total = mirror_events.list_mirror_events(site_store, mirror_code="m1-primary")
    assert total == 2
    assert [row["event"] for row in rows] == ["remove", "install"]


def test_coating_flow_requires_removed_mirror(site_store: Store) -> None:
    make_mirror(site_store)
    event(site_store, "install", "2027-02-01T10:00:00Z")
    with raises_code(StateError, "mirror_installed"):
        event(site_store, "coat", "2027-02-02T10:00:00Z")
    event(site_store, "remove", "2027-02-02T11:00:00Z")
    with raises_code(ValidationError, "coat_result_early", exit_code=2):
        event(site_store, "coat", "2027-02-03T10:00:00Z", coating="silver")
    sent = event(site_store, "coat", "2027-02-03T10:00:00Z")
    assert sent["mirror_status"] == "in-coating"
    with raises_code(StateError, "mirror_not_stored"):
        event(site_store, "install", "2027-02-04T10:00:00Z")
    with raises_code(ValidationError, "coat_result_required"):
        event(site_store, "coat", "2027-02-20T10:00:00Z")
    with raises_code(ValidationError, "reflectivity_above_fresh_cap"):
        event(
            site_store, "coat", "2027-02-20T10:00:00Z", coating="aluminium", reflectivity_bps=9400
        )
    done = event(
        site_store,
        "coat",
        "2027-02-20T10:00:00Z",
        coating="protected-silver",
        reflectivity_bps=9600,
    )
    assert done["mirror_status"] == "stored"
    shown = mirrors.get_mirror(site_store, "m1-primary", as_of="2027-08-20")
    assert shown["coating"] == "protected-silver"
    assert shown["coated_on"] == "2027-02-20"
    # Six months at 20 bps/month from 9600.
    assert shown["predicted_reflectivity_bps"] == 9480


def test_inspect_variance_and_event_order(site_store: Store) -> None:
    make_mirror(site_store)  # aluminium 9200 coated 2027-01-15
    inspected = event(site_store, "inspect", "2027-07-15T10:00:00Z", reflectivity_bps=9000)
    assert inspected["predicted_reflectivity_bps"] == 9050
    assert inspected["variance_bps"] == -50
    assert inspected["mirror_status"] == "stored"
    with raises_code(ConflictError, "mirror_event_out_of_order"):
        event(site_store, "inspect", "2027-07-15T09:00:00Z")
    with raises_code(ValidationError, "cleaning_details_required"):
        event(site_store, "clean", "2027-07-16T10:00:00Z")
    with raises_code(ValidationError, "event_fields_not_allowed"):
        event(site_store, "install", "2027-07-16T10:00:00Z", reflectivity_bps=9000)
    mirrors.retire_mirror(site_store, actor=ACTOR, code="m1-primary")
    with raises_code(StateError, "mirror_retired"):
        event(site_store, "inspect", "2027-07-17T10:00:00Z")


def test_cleaning_gain_cap_operator_and_event(site_store: Store) -> None:
    make_mirror(site_store)
    cf.make_staff(site_store)
    event(site_store, "install", "2027-02-01T10:00:00Z")
    cleaned = cleanings.record_cleaning(
        site_store,
        actor=ACTOR,
        mirror_code="m1-primary",
        cleaned_at="2027-07-15T10:00:00Z",
        method="co2-snow",
        reflectivity_before_bps=8800,
        reflectivity_after_bps=9050,
        operator_staff_code="op-1",
    )
    assert cleaned["gain_bps"] == 250
    assert cleaned["predicted_reflectivity_bps"] == 9050
    assert cleaned["before_variance_bps"] == -250
    rows, total = mirror_events.list_mirror_events(
        site_store, mirror_code="m1-primary", event="clean"
    )
    assert total == 1 and rows[0]["reflectivity_bps"] == 9050
    # Above the aluminium fresh cap (9300) is a recording error.
    with raises_code(ValidationError, "reflectivity_above_fresh_cap", exit_code=2):
        cleanings.record_cleaning(
            site_store,
            actor=ACTOR,
            mirror_code="m1-primary",
            cleaned_at="2027-07-16T10:00:00Z",
            method="wet-wash",
            reflectivity_before_bps=9000,
            reflectivity_after_bps=9350,
        )
    # A damaging cleaning is recorded honestly with a negative gain.
    damaged = cleanings.record_cleaning(
        site_store,
        actor=ACTOR,
        mirror_code="m1-primary",
        cleaned_at="2027-07-17T10:00:00Z",
        method="contact",
        reflectivity_before_bps=9050,
        reflectivity_after_bps=8900,
    )
    assert damaged["gain_bps"] == -150
    with raises_code(ConflictError, "cleaning_exists"):
        cleanings.record_cleaning(
            site_store,
            actor=ACTOR,
            mirror_code="m1-primary",
            cleaned_at="2027-07-17T10:00:00Z",
            method="co2-snow",
            reflectivity_before_bps=8900,
            reflectivity_after_bps=9000,
        )
    listed, total = cleanings.list_cleanings(site_store, mirror_code="m1-primary")
    assert total == 2 and listed[0]["gain_bps"] == -150
    shown = cleanings.get_cleaning(site_store, int(cleaned["id"]))
    assert shown["method"] == "co2-snow" and shown["gain_bps"] == 250


def test_full_mirror_lifecycle_event_log(site_store: Store) -> None:
    # Install, clean, inspect, remove, recoat as dielectric, and
    # reinstall: the append-only log tells the whole story newest
    # first, and the recoat resets the degradation clock.
    make_mirror(site_store)
    event(site_store, "install", "2027-02-01T10:00:00Z", notes="seated after alignment")
    cleanings.record_cleaning(
        site_store,
        actor=ACTOR,
        mirror_code="m1-primary",
        cleaned_at="2027-03-01T10:00:00Z",
        method="co2-snow",
        reflectivity_before_bps=9050,
        reflectivity_after_bps=9150,
    )
    inspected = event(site_store, "inspect", "2027-03-02T10:00:00Z", reflectivity_bps=9140)
    # Aluminium 9200 coated 2027-01-15: one month plus 15/28 of the
    # next at 25 bps/month floors to 38 lost, predicting 9162.
    assert inspected["predicted_reflectivity_bps"] == 9162
    assert inspected["variance_bps"] == -22
    event(site_store, "remove", "2027-09-05T10:00:00Z")
    event(site_store, "coat", "2027-09-06T10:00:00Z")
    completed = event(
        site_store,
        "coat",
        "2027-09-20T10:00:00Z",
        coating="dielectric",
        reflectivity_bps=9900,
    )
    assert completed["mirror_status"] == "stored"
    event(site_store, "install", "2027-09-21T10:00:00Z")
    shown = mirrors.get_mirror(site_store, "m1-primary", as_of="2028-09-20")
    assert shown["status"] == "installed"
    assert shown["coating"] == "dielectric"
    assert shown["fresh_cap_bps"] == 9950
    # Twelve months at 5 bps/month from 9900.
    assert shown["predicted_reflectivity_bps"] == 9840
    assert shown["recoat_due"] is False
    rows, total = mirror_events.list_mirror_events(site_store, mirror_code="m1-primary")
    assert total == 7
    assert [row["event"] for row in rows] == [
        "install",
        "coat",
        "coat",
        "remove",
        "inspect",
        "clean",
        "install",
    ]
    coat_rows, coat_total = mirror_events.list_mirror_events(
        site_store, mirror_code="m1-primary", event="coat"
    )
    assert coat_total == 2
    assert coat_rows[0]["coating"] == "dielectric"
    assert coat_rows[0]["reflectivity_bps"] == 9900
    assert coat_rows[1]["coating"] is None


def test_cleaning_list_filters_by_method_and_operator(site_store: Store) -> None:
    make_mirror(site_store)
    cf.make_staff(site_store)
    cf.make_staff(site_store, "op-2", full_name="Second Operator")
    samples = (
        ("2027-03-01T10:00:00Z", "co2-snow", "op-1", 9000, 9100),
        ("2027-04-01T10:00:00Z", "wet-wash", "op-2", 9050, 9150),
        ("2027-05-01T10:00:00Z", "co2-snow", "op-2", 9100, 9180),
    )
    for cleaned_at, method, operator, before, after in samples:
        cleanings.record_cleaning(
            site_store,
            actor=ACTOR,
            mirror_code="m1-primary",
            cleaned_at=cleaned_at,
            method=method,
            reflectivity_before_bps=before,
            reflectivity_after_bps=after,
            operator_staff_code=operator,
        )
    snow, snow_total = cleanings.list_cleanings(
        site_store, mirror_code="m1-primary", method="co2-snow"
    )
    assert snow_total == 2
    assert [row["gain_bps"] for row in snow] == [80, 100]
    second, second_total = cleanings.list_cleanings(site_store, operator_staff_code="op-2")
    assert second_total == 2
    assert [row["method"] for row in second] == ["co2-snow", "wet-wash"]
    assert second[0]["operator_staff_code"] == "op-2"
