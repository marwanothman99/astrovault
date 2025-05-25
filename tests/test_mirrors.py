"""Mirrors: registry, degradation model, recoat planning (migration 18).

Hand-computed expectations: aluminium loses 25 bps per calendar month,
so 9200 bps coated 2027-01-15 predicts 9050 on 2027-07-15 (six whole
months) and 9038 on 2027-07-30 (6 + 15/31 months, loss floored from
162.09). Silver at 60 bps/month coated 2027-01-31 predicts 9740 on
2027-02-28 (the clamped one-month anniversary) and 9682 on 2027-03-30
(1 + 30/31 months). An 8600 bps aluminium mirror coated 2027-01-15
crosses the 8500 threshold on 2027-05-17: on 2027-05-16 the loss is
still floored to 100 bps, on the 17th it reaches 101.
"""

from datetime import date
from fractions import Fraction

from astrovault import mirror_reports, mirrors
from astrovault.errors import ConflictError, StateError, ValidationError
from astrovault.mirror_model import elapsed_months, predicted_reflectivity_bps, recoat_due_on
from astrovault.store import Store
from tests.conftest import ACTOR, call_with, raises_code


def make_mirror(store: Store, code: str = "m1-primary", **overrides: object) -> dict:
    defaults = {
        "code": "m1-primary",
        "telescope_code": "tel-1",
        "role": "primary",
        "diameter_m": "2.2",
        "substrate": "zerodur",
        "coating": "aluminium",
        "coated_on": "2027-01-15",
        "reflectivity_bps": 9200,
    }
    return call_with(store, mirrors.create_mirror, defaults, {"code": code, **overrides})


def test_degradation_arithmetic_hand_computed() -> None:
    assert elapsed_months(date(2027, 1, 15), date(2027, 7, 30)) == Fraction(201, 31)
    assert elapsed_months(date(2027, 1, 31), date(2027, 2, 28)) == 1
    assert (
        predicted_reflectivity_bps(9200, "aluminium", date(2027, 1, 15), date(2027, 7, 15)) == 9050
    )
    assert (
        predicted_reflectivity_bps(9200, "aluminium", date(2027, 1, 15), date(2027, 7, 30)) == 9038
    )
    assert predicted_reflectivity_bps(9800, "silver", date(2027, 1, 31), date(2027, 2, 28)) == 9740
    assert predicted_reflectivity_bps(9800, "silver", date(2027, 1, 31), date(2027, 3, 30)) == 9682
    # Dielectric at 5 bps/month barely ages; prediction floors at zero.
    assert (
        predicted_reflectivity_bps(9900, "dielectric", date(2027, 1, 15), date(2028, 1, 15)) == 9840
    )
    assert predicted_reflectivity_bps(100, "silver", date(2027, 1, 15), date(2030, 1, 15)) == 0
    assert recoat_due_on(8600, "aluminium", date(2027, 1, 15), 8500) == date(2027, 5, 17)
    assert recoat_due_on(8400, "aluminium", date(2027, 1, 15), 8500) == date(2027, 1, 15)
    with raises_code(ValidationError, "date_before_coating", exit_code=2):
        elapsed_months(date(2027, 1, 15), date(2027, 1, 14))


def test_mirror_create_get_list_and_caps(site_store: Store) -> None:
    created = make_mirror(site_store)
    assert created["status"] == "stored"
    assert created["diameter_milli_m"] == 2200 and created["diameter_m"] == "2.2"
    assert created["fresh_cap_bps"] == 9300
    assert created["degradation_bps_per_month"] == 25
    shown = mirrors.get_mirror(site_store, "m1-primary", as_of="2027-07-30")
    assert shown["predicted_reflectivity_bps"] == 9038
    assert shown["coating_age_days"] == 196
    assert shown["recoat_due"] is False
    # 9200 needs loss > 700 bps: 28 months is exactly 700, due after.
    assert shown["recoat_due_on"] == "2029-05-17"
    make_mirror(
        site_store,
        "m2-secondary",
        role="secondary",
        diameter_milli_m=450,
        diameter_m=None,
        coating="protected-silver",
        reflectivity_bps=9600,
    )
    rows, total = mirrors.list_mirrors(site_store, telescope_code="tel-1", role="secondary")
    assert total == 1 and rows[0]["code"] == "m2-secondary"
    rows, total = mirrors.list_mirrors(site_store, coating="aluminium")
    assert total == 1
    with raises_code(ValidationError, "reflectivity_above_fresh_cap", exit_code=2):
        make_mirror(site_store, "m1-spare", reflectivity_bps=9301)
    with raises_code(ConflictError, "mirror_exists"):
        make_mirror(site_store)
    with raises_code(ValidationError, "invalid_choice"):
        make_mirror(site_store, "m1-x", role="quaternary")
    with raises_code(ValidationError, "out_of_range"):
        make_mirror(site_store, "m1-y", diameter_m="0.001")


def test_mirror_forecast_and_recoat_report(site_store: Store) -> None:
    make_mirror(site_store, reflectivity_bps=8600)
    make_mirror(
        site_store,
        "m2-secondary",
        role="secondary",
        coating="silver",
        coated_on="2026-01-15",
        reflectivity_bps=9800,
    )
    forecast = mirror_reports.mirror_forecast(site_store, "m1-primary", on_date="2027-05-16")
    assert forecast["predicted_reflectivity_bps"] == 8500
    assert forecast["recoat_due"] is False
    assert forecast["recoat_due_on"] == "2027-05-17"
    assert forecast["days_until_due"] == 1
    assert forecast["elapsed_months_milli"] == 4032  # 4 + 1/31 months
    report = mirror_reports.recoat_due_report(site_store, as_of="2027-05-16")
    # Silver secondary: 16 months at 60 bps = 960 lost, 8840 predicted.
    assert report["ok"] is True and report["mirrors_due"] == 0
    assert report["mirrors_judged"] == 2
    report = mirror_reports.recoat_due_report(site_store, as_of="2027-05-17")
    assert report["ok"] is False and report["mirrors_due"] == 1
    records = report["records"]
    assert isinstance(records, list) and records[0]["code"] == "m1-primary"
    # Horizon judging: due within 30 days of 2027-04-20, not yet due then.
    report = mirror_reports.recoat_due_report(site_store, as_of="2027-04-20", horizon_days=30)
    assert report["mirrors_due"] == 1 and report["judged_on"] == "2027-05-20"
    # A stricter threshold pulls the silver secondary in too, worst first.
    report = mirror_reports.recoat_due_report(site_store, as_of="2027-05-17", threshold_bps=9000)
    assert report["mirrors_due"] == 2
    records = report["records"]
    assert isinstance(records, list)
    assert [row["code"] for row in records] == ["m1-primary", "m2-secondary"]
    assert mirror_reports.recoat_due_count(site_store, as_of=date(2027, 5, 17)) == 1
    with raises_code(ValidationError, "out_of_range"):
        mirror_reports.recoat_due_report(site_store, threshold_bps=0)


def test_mirror_retire_rules(site_store: Store) -> None:
    make_mirror(site_store)
    retired = mirrors.retire_mirror(
        site_store, actor=ACTOR, code="m1-primary", reason="cracked edge"
    )
    assert retired["status"] == "retired" and retired["recoat_due"] is False
    with raises_code(StateError, "mirror_already_retired", exit_code=1):
        mirrors.retire_mirror(site_store, actor=ACTOR, code="m1-primary")
    # Retired mirrors leave the recoat judgement entirely.
    report = mirror_reports.recoat_due_report(site_store, as_of="2030-01-01")
    assert report["ok"] is True and report["mirrors_judged"] == 0
