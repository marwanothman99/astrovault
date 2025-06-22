"""Optic train, cleaning effectiveness, and per-night IQ trend.

Hand-computed expectations: two installed mirrors predicted at 9000
and 8000 bps combine to exactly 7200 bps. Cleaning gains of 250, 50,
and -150 bps total 150 with a mean of 50. Nightly medians of the
seeded nights are 800 and 1000 milli-arcsec, whose median (lower of
the two) is 800.

The three-mirror train adds a gold tertiary predicted at 8950 bps:
floor(9000 * 8000 * 8950 / 10000^2) is exactly 6444 bps, and the
train is ok with the threshold sitting exactly on the weakest
mirror's 8000 bps but not one basis point above it. Cleaning
effectiveness paging keeps the worst-mean-first order across
pages, including a mirror whose two contact cleanings lost 150
and 50 bps for a mean of -100. The noon-boundary nights test pins
11:59 UTC to the previous night and 12:00 UTC to the next, and
the refusal tests pin the typed not-found and date-range errors
the CLI maps to exit codes 1 and 2.
"""

from astrovault import cleanings, iq_reports, mirror_reports
from astrovault.errors import NotFoundError, ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code
from tests.test_image_quality import make_iq
from tests.test_mirror_events import event
from tests.test_mirrors import make_mirror


def make_secondary(store: Store, **overrides: object) -> dict:
    """The protected-silver secondary both train tests install."""
    fields: dict[str, object] = {
        "role": "secondary",
        "diameter_m": "0.45",
        "coating": "protected-silver",
        "reflectivity_bps": 8120,
    }
    fields.update(overrides)
    return make_mirror(store, "m2-secondary", **fields)


def record_cleanings(store: Store, samples: tuple[tuple[str, str, str, int, int], ...]) -> None:
    """Record (mirror, at, method, before, after) cleaning samples."""
    for mirror_code, at, method, before, after in samples:
        cleanings.record_cleaning(
            store,
            actor=ACTOR,
            mirror_code=mirror_code,
            cleaned_at=at,
            method=method,
            reflectivity_before_bps=before,
            reflectivity_after_bps=after,
        )


def test_optic_train_combined_reflectivity(site_store: Store) -> None:
    # Aluminium 9150 coated 2027-01-15 predicts 9000 on 2027-07-15
    # (six months at 25 bps); protected-silver 8120 predicts 8000
    # (six months at 20 bps).
    make_mirror(site_store, reflectivity_bps=9150)
    make_secondary(site_store)
    make_mirror(site_store, "m1-spare", reflectivity_bps=9200)
    event(site_store, "install", "2027-02-01T10:00:00Z")
    event(site_store, "install", "2027-02-01T11:00:00Z", code="m2-secondary")
    report = mirror_reports.optic_train_report(
        site_store, telescope_code="tel-1", as_of="2027-07-15"
    )
    assert report["ok"] is False  # secondary below the 8500 threshold
    assert report["combined_reflectivity_bps"] == 7200
    assert report["installed_roles"] == ["primary", "secondary"]
    assert report["weakest_mirror"] == "m2-secondary"
    assert report["weakest_predicted_bps"] == 8000
    assert report["mirrors_below_threshold"] == ["m2-secondary"]
    relaxed = mirror_reports.optic_train_report(
        site_store, telescope_code="tel-1", as_of="2027-07-15", threshold_bps=8000
    )
    assert relaxed["ok"] is True
    # Removing the primary leaves a train that cannot be ok.
    event(site_store, "remove", "2027-07-16T10:00:00Z")
    report = mirror_reports.optic_train_report(
        site_store, telescope_code="tel-1", as_of="2027-07-16", threshold_bps=1000
    )
    assert report["ok"] is False and report["has_primary"] is False
    assert report["combined_reflectivity_bps"] == 8000


def test_cleaning_effectiveness_report(site_store: Store) -> None:
    make_mirror(site_store)
    make_secondary(site_store, coating="aluminium", reflectivity_bps=9200)
    samples = (
        ("m1-primary", "2027-03-01T10:00:00Z", "co2-snow", 8800, 9050),
        ("m1-primary", "2027-04-01T10:00:00Z", "co2-snow", 9000, 9050),
        ("m1-primary", "2027-05-01T10:00:00Z", "contact", 9050, 8900),
        ("m2-secondary", "2027-03-01T10:00:00Z", "wet-wash", 8500, 8900),
    )
    record_cleanings(site_store, samples)
    report = cleanings.cleaning_effectiveness_report(site_store)
    assert report["mirrors_judged"] == 2
    records = report["records"]
    assert isinstance(records, list)
    primary, secondary = records
    assert primary["mirror_code"] == "m1-primary"  # worst mean first
    assert primary["cleanings"] == 3
    assert primary["total_gain_bps"] == 150
    assert primary["mean_gain_bps"] == 50
    assert primary["best_gain_bps"] == 250
    assert primary["worst_gain_bps"] == -150
    assert primary["methods"] == {"co2-snow": 2, "contact": 1}
    assert secondary["mean_gain_bps"] == 400
    scoped = cleanings.cleaning_effectiveness_report(site_store, mirror_code="m2-secondary")
    assert scoped["total"] == 1


def test_iq_nights_trend_report(site_store: Store) -> None:
    samples = (
        ("2027-03-01T20:00:00Z", "0.8"),
        ("2027-03-01T22:00:00Z", "1.0"),
        ("2027-03-02T00:00:00Z", "1.2"),
        ("2027-03-02T02:00:00Z", "0.6"),
        ("2027-03-02T20:00:00Z", "0.9"),
        ("2027-03-02T22:00:00Z", "1.1"),
        ("2027-03-03T01:00:00Z", "1.3"),
    )
    for recorded_at, seeing in samples:
        make_iq(site_store, recorded_at=recorded_at, seeing=seeing)
    report = iq_reports.iq_nights_report(
        site_store, site_code="cerro-alto", from_date="2027-03-01", to_date="2027-03-02"
    )
    assert report["ok"] is True
    assert report["nights"] == 2 and report["readings"] == 7
    assert report["median_of_nightly_medians_milli_arcsec"] == 800
    records = report["records"]
    assert isinstance(records, list)
    assert records[0]["night"] == "2027-03-01"
    assert records[0]["median_seeing_milli_arcsec"] == 800
    assert records[1]["night"] == "2027-03-02"
    assert records[1]["median_seeing_milli_arcsec"] == 1100
    assert records[1]["p90_seeing_milli_arcsec"] == 1300
    empty = iq_reports.iq_nights_report(
        site_store, site_code="cerro-alto", from_date="2027-04-01", to_date="2027-04-02"
    )
    assert empty["ok"] is False and empty["nights"] == 0


def test_optic_train_empty_and_cleaning_empty(site_store: Store) -> None:
    report = mirror_reports.optic_train_report(site_store, telescope_code="tel-1")
    assert report["ok"] is False
    assert report["installed_mirrors"] == 0
    assert report["combined_reflectivity_bps"] is None
    assert report["weakest_mirror"] is None
    assert report["installed_roles"] == []
    effectiveness = cleanings.cleaning_effectiveness_report(site_store)
    assert effectiveness["mirrors_judged"] == 0
    assert effectiveness["records"] == []
    assert effectiveness["total"] == 0
    nights = iq_reports.iq_nights_report(site_store, site_code="cerro-alto")
    assert nights["ok"] is False
    assert nights["median_of_nightly_medians_milli_arcsec"] is None


def test_iq_nights_telescope_scope_and_paging(site_store: Store) -> None:
    make_iq(site_store, recorded_at="2027-03-01T20:00:00Z", seeing="0.8")
    make_iq(
        site_store,
        recorded_at="2027-03-01T21:00:00Z",
        seeing="1.4",
        telescope_code="tel-1",
        source="science-frame",
    )
    make_iq(site_store, recorded_at="2027-03-02T20:00:00Z", seeing="0.9")
    scoped = iq_reports.iq_nights_report(site_store, site_code="cerro-alto", telescope_code="tel-1")
    assert scoped["nights"] == 1
    assert scoped["readings"] == 1
    records = scoped["records"]
    assert isinstance(records, list)
    assert records[0]["median_seeing_milli_arcsec"] == 1400
    page = iq_reports.iq_nights_report(site_store, site_code="cerro-alto", limit=1, offset=1)
    assert page["total"] == 2
    page_records = page["records"]
    assert isinstance(page_records, list) and len(page_records) == 1
    assert page_records[0]["night"] == "2027-03-02"


def test_optic_train_three_mirror_product_floors(site_store: Store) -> None:
    # On 2027-07-15, six months after coating: aluminium primary
    # 9150 - 150 = 9000, protected-silver secondary 8120 - 120 =
    # 8000, gold tertiary 9010 - 60 = 8950. The combined train is
    # floor(9000 * 8000 * 8950 / 10000^2) = 6444 bps exactly.
    make_mirror(site_store, reflectivity_bps=9150)
    make_secondary(site_store)
    make_mirror(
        site_store,
        "m3-tertiary",
        role="tertiary",
        diameter_m="0.2",
        coating="gold",
        reflectivity_bps=9010,
    )
    event(site_store, "install", "2027-02-01T10:00:00Z")
    event(site_store, "install", "2027-02-01T11:00:00Z", code="m2-secondary")
    event(site_store, "install", "2027-02-01T12:00:00Z", code="m3-tertiary")
    report = mirror_reports.optic_train_report(
        site_store, telescope_code="tel-1", as_of="2027-07-15", threshold_bps=8000
    )
    assert report["ok"] is True  # weakest sits exactly on threshold
    assert report["combined_reflectivity_bps"] == 6444
    assert report["installed_mirrors"] == 3
    assert report["installed_roles"] == ["primary", "secondary", "tertiary"]
    assert report["weakest_mirror"] == "m2-secondary"
    records = report["records"]
    assert isinstance(records, list)
    assert [record["predicted_reflectivity_bps"] for record in records] == [9000, 8000, 8950]
    stricter = mirror_reports.optic_train_report(
        site_store, telescope_code="tel-1", as_of="2027-07-15", threshold_bps=8001
    )
    assert stricter["ok"] is False
    assert stricter["mirrors_below_threshold"] == ["m2-secondary"]


def test_cleaning_effectiveness_paging_and_negative_mean(site_store: Store) -> None:
    make_mirror(site_store)
    make_secondary(site_store, coating="aluminium", reflectivity_bps=9200)
    samples = (
        ("m1-primary", "2027-03-01T10:00:00Z", "contact", 9050, 8900),
        ("m1-primary", "2027-04-01T10:00:00Z", "contact", 8900, 8850),
        ("m2-secondary", "2027-03-05T10:00:00Z", "co2-snow", 8500, 8750),
    )
    record_cleanings(site_store, samples)
    first_page = cleanings.cleaning_effectiveness_report(site_store, limit=1)
    assert first_page["total"] == 2 and first_page["mirrors_judged"] == 2
    records = first_page["records"]
    assert isinstance(records, list) and len(records) == 1
    # Gains -150 and -50: total -200 over two cleanings, mean -100,
    # so the primary sorts ahead of the secondary's +250 mean.
    assert records[0]["mirror_code"] == "m1-primary"
    assert records[0]["total_gain_bps"] == -200
    assert records[0]["mean_gain_bps"] == -100
    assert records[0]["best_gain_bps"] == -50
    assert records[0]["worst_gain_bps"] == -150
    assert records[0]["last_cleaned_at"] == "2027-04-01T10:00:00Z"
    assert records[0]["methods"] == {"contact": 2}
    second_page = cleanings.cleaning_effectiveness_report(site_store, limit=1, offset=1)
    page_records = second_page["records"]
    assert isinstance(page_records, list) and len(page_records) == 1
    assert page_records[0]["mirror_code"] == "m2-secondary"
    assert page_records[0]["mean_gain_bps"] == 250


def test_iq_nights_noon_boundary_and_refusals(site_store: Store) -> None:
    # 11:59 UTC still belongs to the previous noon-to-noon night;
    # 12:00 starts the next one.
    make_iq(site_store, recorded_at="2027-03-01T11:59:00Z", seeing="1.1")
    make_iq(site_store, recorded_at="2027-03-01T12:00:00Z", seeing="0.7")
    make_iq(site_store, recorded_at="2027-03-01T13:00:00Z", seeing="0.9", source="manual")
    report = iq_reports.iq_nights_report(site_store, site_code="cerro-alto")
    assert report["nights"] == 2 and report["readings"] == 3
    records = report["records"]
    assert isinstance(records, list)
    assert records[0]["night"] == "2027-02-28"
    assert records[0]["readings"] == 1
    assert records[0]["median_seeing_milli_arcsec"] == 1100
    assert records[0]["p10_seeing_milli_arcsec"] == 1100
    assert records[0]["p90_seeing_milli_arcsec"] == 1100
    assert records[1]["night"] == "2027-03-01"
    assert records[1]["min_seeing_milli_arcsec"] == 700
    assert records[1]["max_seeing_milli_arcsec"] == 900
    # Median of the nightly medians (1100, 700) is the lower, 700.
    assert report["median_of_nightly_medians_milli_arcsec"] == 700
    with raises_code(ValidationError, "invalid_date_range", 2):
        iq_reports.iq_nights_report(
            site_store, site_code="cerro-alto", from_date="2027-03-02", to_date="2027-03-01"
        )
    with raises_code(NotFoundError, "site_not_found"):
        iq_reports.iq_nights_report(site_store, site_code="nowhere")
    with raises_code(NotFoundError, "mirror_not_found"):
        cleanings.cleaning_effectiveness_report(site_store, mirror_code="ghost")
    with raises_code(NotFoundError, "telescope_not_found"):
        mirror_reports.optic_train_report(site_store, telescope_code="ghost")
