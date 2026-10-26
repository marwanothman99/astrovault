"""AO error budgets: RSS total, dominant term, measured comparison.

The seed budget is the hand-computed 30/40/0/0/0 case: RSS exactly
50 nm, dominant temporal at 1600/2500 of variance = 6400 bps. A
measured 60 nm is over by 10; a measured 50 nm meets it exactly.
"""

from __future__ import annotations

from astrovault import ao_budgets
from astrovault.errors import NotFoundError, StateError, ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, factory, raises_code
from tests.test_ao_systems import make_performance, seed_ao

make_budget = factory(
    ao_budgets.create_ao_budget,
    {
        "code": "budget-1",
        "ao_system_code": "ao-1",
        "name": "Design budget",
        "fitting_nm": 30,
        "temporal_nm": 40,
        "measurement_nm": 0,
        "aliasing_nm": 0,
        "anisoplanatism_nm": 0,
    },
)


def test_create_budget_derived_fields(store: Store) -> None:
    seed_ao(store)
    row = make_budget(store)
    assert row["total_rss_nm"] == 50
    assert row["dominant_term"] == "temporal" and row["dominant_term_nm"] == 40
    assert row["dominant_variance_share_bps"] == 6400
    assert row["status"] == "active"
    fetched = ao_budgets.get_ao_budget(store, "budget-1")
    assert fetched["total_rss_nm"] == 50


def test_budget_refusals_and_lifecycle(store: Store) -> None:
    seed_ao(store)
    with raises_code(ValidationError, "empty_error_budget", 2):
        make_budget(
            store,
            fitting_nm=0,
            temporal_nm=0,
            measurement_nm=0,
            aliasing_nm=0,
            anisoplanatism_nm=0,
        )
    with raises_code(NotFoundError, "ao_system_not_found", 1):
        make_budget(store, ao_system_code="ghost")
    with raises_code(ValidationError, "out_of_range", 2):
        make_budget(store, fitting_nm=-1)
    make_budget(store)
    ao_budgets.set_ao_budget_status(store, actor=ACTOR, code="budget-1", status="superseded")
    rows, total = ao_budgets.list_ao_budgets(store, ao_system_code="ao-1")
    assert total == 1 and rows[0]["status"] == "superseded"
    ao_budgets.set_ao_budget_status(store, actor=ACTOR, code="budget-1", status="active")
    with raises_code(StateError, "already_in_state", 1):
        ao_budgets.set_ao_budget_status(store, actor=ACTOR, code="budget-1", status="active")


def test_update_budget(store: Store) -> None:
    seed_ao(store)
    make_budget(store)
    row = ao_budgets.update_ao_budget(store, actor=ACTOR, code="budget-1", measurement_nm=120)
    # sqrt(30^2+40^2+120^2) = sqrt(16900) = 130 exactly.
    assert row["total_rss_nm"] == 130 and row["dominant_term"] == "measurement"
    with raises_code(ValidationError, "empty_error_budget", 2):
        ao_budgets.update_ao_budget(
            store, actor=ACTOR, code="budget-1", fitting_nm=0, temporal_nm=0, measurement_nm=0
        )
    with raises_code(ValidationError, "no_changes", 2):
        ao_budgets.update_ao_budget(store, actor=ACTOR, code="budget-1")
    with raises_code(NotFoundError, "ao_error_budget_not_found", 1):
        ao_budgets.update_ao_budget(store, actor=ACTOR, code="ghost", fitting_nm=1)


def test_compare_budget_stated_measured(store: Store) -> None:
    seed_ao(store)
    make_budget(store)
    over = ao_budgets.compare_ao_budget(store, "budget-1", measured_nm=60, wavelength_nm=1650)
    assert over["ok"] is False and over["over_by_nm"] == 10 and over["margin_nm"] == -10
    assert over["measured_source"] == "stated"
    # Maréchal at 50 nm / 1650 nm: exp(-(2*pi*50/1650)^2) = 9644 bps.
    assert over["budget_predicted_strehl_bps"] == 9644
    assert over["marechal_reliable"] is True
    met = ao_budgets.compare_ao_budget(store, "budget-1", measured_nm=50)
    assert met["ok"] is True and met["over_by_nm"] == 0 and met["margin_nm"] == 0
    assert "wavelength_nm" not in met


def test_compare_budget_latest_performance(store: Store) -> None:
    seed_ao(store)
    make_budget(store)
    empty = ao_budgets.compare_ao_budget(store, "budget-1")
    assert empty["ok"] is False and empty["measured_residual_nm"] is None
    assert empty["measured_source"] is None and empty["over_by_nm"] is None
    make_performance(store, residual_rms_nm=45)
    report = ao_budgets.compare_ao_budget(store, "budget-1", wavelength_nm=1650)
    assert report["ok"] is True and report["measured_residual_nm"] == 45
    assert report["measured_source"] == "latest-performance"
    assert report["measured_at"] == "2027-03-01T21:00:00Z"
    assert report["measured_predicted_strehl_bps"] is not None
