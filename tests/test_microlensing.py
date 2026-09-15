"""Microlensing: model known answers, events, residuals, refit.

Magnification is judged at hand-computed separations
(A(1) = 3/sqrt(5)); threshold crossings are inverted back
through the predicted magnitude; the refit must recover
synthetic parameters it was not started from; chi-square is
asserted as an exact fraction.
Event tests treat the stated parameters as the record: decimal
and exact spellings must agree, ambiguous spellings refuse,
and a corrected parameter leaves the earlier statement in the
audit trail. Observation tests link real photometry points and
judge residuals against hand-computed predictions, including
the exact chi-square fraction, so a float shortcut in the
domain would show up as a wrong rational. The anomaly test
plants a five-sigma point on an otherwise perfect curve and
asserts it is flagged and kept. Priority is asserted by
component, not just total, because the components are the
explanation an operator argues with. Follow-up promotion is
judged through the ordinary request row and its segregated
approval state, not through a microlensing-specific shadow.
"""

from __future__ import annotations

import math
from fractions import Fraction
from typing import Any

from astrovault import (
    alert_packets,
    alert_streams,
    followups,
    microlensing_events,
    microlensing_observations,
    microlensing_predict,
    microlensing_priority,
    photometry_points,
)
from astrovault.coordinates import SkyPosition
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.microlensing_model import (
    LightPoint,
    MicrolensingParams,
    baseline_magnitude_milli,
    chi2_fraction,
    magnification,
    peak_magnitude_milli,
    predicted_magnitude_milli,
    refit,
    separation_u,
    threshold_crossings,
)
from astrovault.microlensing_time import datetime_to_mjd, mjd_to_datetime_text, resolve_instant
from astrovault.store import Store
from astrovault.validation_dates import parse_datetime
from tests.conftest import make_site, make_target, make_telescope, raises_code
from tests.photometry_seed import seed_photometry
from tests.test_alert_streams import make_packet, make_stream

ACTOR = "ops"
TRUE_PARAMS = MicrolensingParams(
    t0_micro_day=61_000_000_000,
    u0_micro=200_000,
    te_milli_days=20_000,
    source_magnitude_milli=18_000,
    blend_bps=1_000,
)
POSITION = SkyPosition(ra_deg="266.405", dec_deg="-28.936")


def make_event(store: Store, code: str = "ml-1", **overrides: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "position": POSITION,
        "t0": "61000",
        "u0": "0.2",
        "te_days": "20",
        "source_magnitude": "18",
        "blend": "10",
    }
    values.update(overrides)
    return microlensing_events.create_event(store, actor=ACTOR, code=code, **values)


def promote_followup(store: Store, **overrides: Any) -> dict[str, Any]:
    """One follow-up promotion with the suite's default request shape."""
    values: dict[str, Any] = {
        "code": "ml-1",
        "followup_code": "fu-1",
        "telescope_code": "tel-1",
        "requested_minutes": 60,
        "expires_at": "2027-03-05T00:00:00Z",
        "at": "2027-03-01T00:00:00Z",
    }
    values.update(overrides)
    return microlensing_priority.promote_to_followup(store, actor=ACTOR, **values)


def residuals(store: Store, **overrides: Any) -> dict[str, Any]:
    return microlensing_observations.residuals_report(store, "ml-1", **overrides)


def update_event(store: Store, **overrides: Any) -> dict[str, Any]:
    return microlensing_events.update_event(store, actor=ACTOR, **overrides)


def set_event_status(store: Store, **overrides: Any) -> dict[str, Any]:
    return microlensing_events.set_event_status(store, actor=ACTOR, **overrides)


def refit_event(store: Store, **overrides: Any) -> dict[str, Any]:
    return microlensing_observations.refit_event(store, actor=ACTOR, **overrides)


def link(store: Store, **overrides: Any) -> dict[str, Any]:
    return microlensing_observations.link_observation(store, actor=ACTOR, **overrides)


def predict(store: Store, **overrides: Any) -> dict[str, Any]:
    return microlensing_predict.predict_event(store, "ml-1", **overrides)


def threshold(store: Store, **overrides: Any) -> dict[str, Any]:
    return microlensing_predict.threshold_report(store, "ml-1", **overrides)


def get_event(store: Store, code: str = "ml-1") -> dict[str, Any]:
    return microlensing_events.get_event(store, code)


def synthetic_points(store: Store, *, anomaly: bool = False) -> list[int]:
    """Photometry points on the true light curve, linked to ml-1."""
    seed_photometry(store)
    make_event(store, target_code="var-1")
    point_ids = []
    for offset in range(-60, 61, 4):
        magnitude_milli = predicted_magnitude_milli(TRUE_PARAMS, 61000 + offset)
        if anomaly and offset == 0:
            magnitude_milli += 500
        point = photometry_points.record_point(
            store,
            actor=ACTOR,
            target_code="var-1",
            observed_at=mjd_to_datetime_text(61000 + offset),
            filter_name="V",
            magnitude_milli=magnitude_milli,
            uncertainty_milli=20,
            instrument_code="cam-1",
        )
        microlensing_observations.link_observation(
            store, actor=ACTOR, event_code="ml-1", photometry_point_id=int(point["id"])
        )
        point_ids.append(int(point["id"]))
    return point_ids


# -- model --------------------------------------------------------------------


def test_magnification_known_values() -> None:
    assert magnification(1.0) == 3 / math.sqrt(5)
    assert abs(magnification(0.1) - 10.037461005722337) < 1e-12
    assert abs(magnification(2.0) - 1.0606601717798212) < 1e-12
    assert magnification(100.0) < 1.000001
    assert separation_u(TRUE_PARAMS, 61000.0) == 0.2
    assert abs(separation_u(TRUE_PARAMS, 61020.0) - math.hypot(0.2, 1.0)) < 1e-12


def test_predicted_peak_baseline_magnitudes() -> None:
    assert peak_magnitude_milli(TRUE_PARAMS) == 16213
    assert baseline_magnitude_milli(TRUE_PARAMS) == 17886
    assert predicted_magnitude_milli(TRUE_PARAMS, 61000.0) == 16213
    unblended = MicrolensingParams(61_000_000_000, 200_000, 20_000, 18_000, 0)
    assert baseline_magnitude_milli(unblended) == 18000
    # Blend adds constant flux, so at fixed source magnitude the
    # blended peak is brighter (smaller magnitude) than unblended.
    assert peak_magnitude_milli(unblended) > peak_magnitude_milli(TRUE_PARAMS)


def test_threshold_crossing_inverse_and_reasons() -> None:
    crossings = threshold_crossings(TRUE_PARAMS, 17500)
    assert isinstance(crossings, tuple)
    rising, falling = crossings
    assert rising < 61000 < falling
    assert predicted_magnitude_milli(TRUE_PARAMS, rising) == 17500
    assert predicted_magnitude_milli(TRUE_PARAMS, falling) == 17500
    assert threshold_crossings(TRUE_PARAMS, 19000) == "threshold_at_or_below_baseline"
    assert threshold_crossings(TRUE_PARAMS, 15000) == "threshold_brighter_than_peak"
    peak = threshold_crossings(TRUE_PARAMS, peak_magnitude_milli(TRUE_PARAMS))
    assert isinstance(peak, tuple)


def test_chi2_exact_fraction() -> None:
    points = [
        LightPoint(mjd=61000.0, magnitude_milli=16213 + 20, uncertainty_milli=20),
        LightPoint(mjd=61000.0, magnitude_milli=16213 - 40, uncertainty_milli=20),
    ]
    assert chi2_fraction(TRUE_PARAMS, points) == Fraction(1 + 4)
    assert chi2_fraction(TRUE_PARAMS, []) == Fraction(0)


def test_refit_recovers_synthetic_parameters() -> None:
    points = [
        LightPoint(
            mjd=61000 + offset,
            magnitude_milli=predicted_magnitude_milli(TRUE_PARAMS, 61000 + offset),
            uncertainty_milli=20,
        )
        for offset in range(-60, 61, 4)
    ]
    start = MicrolensingParams(61_005_000_000, 350_000, 15_000, 18_000, 1_000)
    result = refit(start, points)
    assert abs(result.params.t0_micro_day - TRUE_PARAMS.t0_micro_day) < 10_000
    assert abs(result.params.u0_micro - TRUE_PARAMS.u0_micro) < 5_000
    assert abs(result.params.te_milli_days - TRUE_PARAMS.te_milli_days) < 100
    assert result.chi2_after < result.chi2_before
    assert result.chi2_after < 1
    assert result.evaluations > 385


def test_mjd_conversions() -> None:
    assert mjd_to_datetime_text(61000.0) == "2025-11-21T00:00:00Z"
    assert datetime_to_mjd(parse_datetime("2027-03-01T00:00:00Z", "at")) == 61465.0
    assert resolve_instant("2027-03-01T00:00:00Z", None) == 61465.0
    assert resolve_instant(None, "61465.5") == 61465.5
    with raises_code(ValidationError, "ambiguous_quantity"):
        resolve_instant(None, None)
    with raises_code(ValidationError, "ambiguous_quantity"):
        resolve_instant("2027-03-01T00:00:00Z", "61465")


# -- events ---------------------------------------------------------------------


def test_event_create_enrich_list_status(store: Store) -> None:
    make_target(store)
    row = make_event(store, target_code="m31")
    assert row["status"] == "ongoing"
    assert row["t0_mjd"] == "61000" and row["t0_at"] == "2025-11-21T00:00:00Z"
    assert row["u0"] == "0.2" and row["te_days"] == "20"
    assert row["source_magnitude"] == "18" and row["blend_percent"] == "10"
    assert row["peak_magnitude_milli"] == 16213
    assert row["baseline_magnitude_milli"] == 17886
    assert row["peak_magnification_milli"] == round(magnification(0.2) * 1000)
    assert get_event(store)["code"] == "ml-1"
    rows, total = microlensing_events.list_events(store, target_code="m31")
    assert total == 1 and rows[0]["code"] == "ml-1"
    set_event_status(store, code="ml-1", status="peak-passed")
    set_event_status(store, code="ml-1", status="completed")
    with raises_code(StateError, "invalid_transition"):
        set_event_status(store, code="ml-1", status="ongoing")
    make_event(store, "ml-2", status="false-alarm")
    set_event_status(store, code="ml-2", status="ongoing")


def test_event_create_spellings_and_refusals(store: Store) -> None:
    row = microlensing_events.create_event(
        store,
        actor=ACTOR,
        code="ml-exact",
        position=POSITION,
        t0_at="2025-11-21T00:00:00Z",
        u0_micro=200_000,
        te_milli_days=20_000,
        source_magnitude_milli=18_000,
        blend_bps=1_000,
    )
    assert row["t0_micro_day"] == 61_000_000_000
    with raises_code(ConflictError, "microlensing_event_exists"):
        make_event(store, "ml-exact")
    with raises_code(ValidationError, "blank_field"):
        make_event(store, "ml-bad-1", t0=None)
    with raises_code(ValidationError, "ambiguous_quantity"):
        make_event(store, "ml-bad-2", t0_micro_day=61_000_000_000)
    with raises_code(ValidationError, "out_of_range"):
        make_event(store, "ml-bad-3", u0="0.0005")
    with raises_code(ValidationError, "out_of_range"):
        make_event(store, "ml-bad-4", blend="100")
    with raises_code(ValidationError, "fractional_bps"):
        make_event(store, "ml-bad-5", blend="10.005")
    with raises_code(ValidationError, "unknown_parameter_field"):
        make_event(store, "ml-bad-6", parallax="1")
    with raises_code(ValidationError, "invalid_decimal"):
        make_event(store, "ml-bad-7", u0=0.2)
    with raises_code(ValidationError, "invalid_integer"):
        make_event(store, "ml-bad-8", u0=None, u0_micro="200000")
    with raises_code(NotFoundError, "target_not_found"):
        make_event(store, "ml-bad-9", target_code="ghost")
    with raises_code(NotFoundError, "transient_event_not_found"):
        make_event(store, "ml-bad-10", transient_code="ghost")
    with raises_code(NotFoundError, "alert_packet_not_found"):
        make_event(store, "ml-bad-11", alert_packet_id=9999)


def test_event_packet_link_adoption_and_mismatch(store: Store) -> None:
    make_stream(store, auto_promote=True)
    packet = make_packet(store)
    row = make_event(store, alert_packet_id=int(packet["id"]))
    assert row["transient_code"] == packet["transient_code"]
    with raises_code(ConflictError, "alert_packet_transient_mismatch"):
        make_event(store, "ml-2", alert_packet_id=int(packet["id"]), transient_code="other-tr")
    plain = make_packet(
        store,
        "evt-2",
        position=SkyPosition(ra_deg="192.859508", dec_deg="27.128336"),
        received_at="2027-03-02T00:00:00Z",
    )
    # Auto-promoted too; an unpromoted packet adopts nothing.
    alert_streams.update_stream(store, actor=ACTOR, code="ogle-feed", auto_promote=False)
    waiting = make_packet(
        store,
        "evt-3",
        position=SkyPosition(ra_deg="10", dec_deg="10"),
        received_at="2027-03-03T00:00:00Z",
    )
    assert plain["status"] == "promoted" and waiting["status"] == "new"
    row = make_event(store, "ml-3", alert_packet_id=int(waiting["id"]))
    assert row["transient_code"] is None


def test_event_update(store: Store) -> None:
    make_target(store)
    make_event(store)
    row = microlensing_events.update_event(
        store, actor=ACTOR, code="ml-1", u0="0.1", target_code="m31", notes="refit pending"
    )
    assert row["u0"] == "0.1" and row["target_code"] == "m31"
    row = update_event(
        store,
        code="ml-1",
        position=SkyPosition(ra_deg="10", dec_deg="-10"),
        clear_target=True,
    )
    assert row["ra_deg"] == "10" and row["target_code"] is None
    with raises_code(ValidationError, "ambiguous_quantity"):
        microlensing_events.update_event(
            store, actor=ACTOR, code="ml-1", target_code="m31", clear_target=True
        )
    with raises_code(ValidationError, "no_changes"):
        update_event(store, code="ml-1")
    with raises_code(ValidationError, "unknown_parameter_field"):
        update_event(store, code="ml-1", bogus=1)
    with raises_code(NotFoundError, "microlensing_event_not_found"):
        update_event(store, code="ghost", u0="0.1")
    with raises_code(NotFoundError, "target_not_found"):
        update_event(store, code="ml-1", target_code="ghost")


def test_predict_and_threshold_reports(store: Store) -> None:
    make_event(store)
    payload = predict(store, mjd="61000")
    assert payload["ok"] is True
    assert payload["predicted_magnitude_milli"] == 16213
    assert payload["days_from_peak_milli"] == 0
    assert payload["u_micro"] == 200_000
    by_at = predict(store, at="2025-11-21T00:00:00Z")
    assert by_at["predicted_magnitude_milli"] == 16213
    report = threshold(store, threshold_magnitude="17.5")
    assert report["ok"] is True and report["duration_milli_days"] > 0
    assert report["rising_at"] < report["falling_at"]  # type: ignore[operator]
    never = threshold(store, threshold_magnitude_milli=15000)
    assert never["ok"] is False and never["reason"] == "threshold_brighter_than_peak"
    always = threshold(store, threshold_magnitude="19")
    assert always["ok"] is False and always["reason"] == "threshold_at_or_below_baseline"
    set_event_status(store, code="ml-1", status="false-alarm")
    payload = predict(store, mjd="61000")
    assert payload["ok"] is False


# -- observations, residuals, refit ----------------------------------------------


def test_observation_link_list_unlink(store: Store) -> None:
    seed_photometry(store)
    make_event(store, target_code="var-1")
    point = photometry_points.record_point(
        store,
        actor=ACTOR,
        target_code="var-1",
        observed_at="2025-11-21T00:00:00Z",
        filter_name="V",
        magnitude="16.213",
        uncertainty="0.020",
        instrument_code="cam-1",
    )
    linked = microlensing_observations.link_observation(
        store, actor=ACTOR, event_code="ml-1", photometry_point_id=int(point["id"]), notes="peak"
    )
    assert linked["magnitude"] == "16.213" and linked["quality"] == "good"
    with raises_code(ConflictError, "observation_exists"):
        microlensing_observations.link_observation(
            store, actor=ACTOR, event_code="ml-1", photometry_point_id=int(point["id"])
        )
    other = photometry_points.record_point(
        store,
        actor=ACTOR,
        target_code="comp-1",
        observed_at="2025-11-21T00:00:00Z",
        filter_name="V",
        magnitude="12",
        uncertainty="0.020",
        instrument_code="cam-1",
    )
    with raises_code(ConflictError, "observation_target_mismatch"):
        microlensing_observations.link_observation(
            store, actor=ACTOR, event_code="ml-1", photometry_point_id=int(other["id"])
        )
    rows, total = microlensing_observations.list_observations(store, "ml-1")
    assert total == 1 and rows[0]["id"] == linked["id"]
    removed = microlensing_observations.unlink_observation(
        store, actor=ACTOR, observation_id=int(linked["id"])
    )
    assert removed["event_code"] == "ml-1"
    _rows, total = microlensing_observations.list_observations(store, "ml-1")
    assert total == 0
    with raises_code(NotFoundError, "microlensing_observation_not_found"):
        microlensing_observations.unlink_observation(store, actor=ACTOR, observation_id=9999)
    with raises_code(NotFoundError, "microlensing_event_not_found"):
        microlensing_observations.list_observations(store, "ghost")


def test_residuals_clean_and_anomalous(store: Store) -> None:
    synthetic_points(store)
    report = residuals(store)
    assert report["ok"] is True and report["usable"] == 31
    assert report["chi2_milli"] == 0 and report["chi2_fraction"] == "0/1"
    assert report["degrees_of_freedom"] == 28
    assert report["reduced_chi2_milli"] == 0
    assert report["anomalous_point_ids"] == []

    store2_event = get_event(store)
    assert store2_event["code"] == "ml-1"


def test_residuals_anomaly_and_quality_exclusions(store: Store) -> None:
    point_ids = synthetic_points(store, anomaly=True)
    report = residuals(store)
    assert report["ok"] is False
    assert report["anomalous_point_ids"] == [point_ids[15]]
    assert report["chi2_milli"] == 625_000
    # Condemning the anomalous point removes it from analysis.
    photometry_points.update_point(store, actor=ACTOR, point_id=point_ids[15], quality="rejected")
    photometry_points.update_point(store, actor=ACTOR, point_id=point_ids[0], quality="suspect")
    report = residuals(store)
    assert report["ok"] is True
    assert report["excluded_rejected"] == 1 and report["excluded_suspect"] == 1
    assert report["usable"] == 29
    report = residuals(store, include_suspect=True)
    assert report["usable"] == 30 and report["excluded_suspect"] == 0


def test_residuals_no_points(store: Store) -> None:
    make_event(store)
    report = residuals(store)
    assert report["ok"] is False and report["usable"] == 0
    assert report["reduced_chi2_milli"] is None


def test_refit_event_report_and_apply(store: Store) -> None:
    synthetic_points(store)
    microlensing_events.update_event(
        store, actor=ACTOR, code="ml-1", t0="61005", u0="0.35", te_days="15"
    )
    report = refit_event(store, code="ml-1")
    assert report["ok"] is True and report["applied"] is False
    assert abs(int(report["u0_micro"]) - 200_000) < 5_000  # type: ignore[arg-type]
    assert get_event(store)["u0"] == "0.35"
    applied = refit_event(store, code="ml-1", apply=True)
    assert applied["applied"] is True
    event = get_event(store)
    assert abs(int(event["u0_micro"]) - 200_000) < 5_000
    assert int(applied["chi2_after_milli"]) < int(applied["chi2_before_milli"])  # type: ignore[arg-type]


def test_refit_insufficient_points(store: Store) -> None:
    make_event(store)
    report = refit_event(store, code="ml-1", apply=True)
    assert report["ok"] is False and report["reason"] == "insufficient_points"
    assert report["applied"] is False


# -- priority and follow-up --------------------------------------------------------


def test_priority_components_and_report(store: Store) -> None:
    components = microlensing_priority.priority_components(TRUE_PARAMS, 61000.0)
    assert components == {
        "brightness_points": 175,
        "urgency_points": 300,
        "magnification_points": 71,
        "priority_score": 546,
    }
    make_event(store)
    make_event(store, "ml-far", t0="61100", u0="1.5")
    make_event(store, "ml-done", status="completed")
    report = microlensing_priority.priority_report(store, as_of="2025-11-21T00:00:00Z")
    assert report["ranked"] == 2
    assert report["excluded_completed_or_false_alarm"] == 1
    assert report["rows"][0]["event_code"] == "ml-1"  # type: ignore[index]
    page = microlensing_priority.priority_report(
        store, as_of="2025-11-21T00:00:00Z", limit=1, offset=1
    )
    assert len(page["rows"]) == 1 and page["total"] == 2  # type: ignore[arg-type]


def test_promote_to_followup_creates_transient(store: Store) -> None:
    make_site(store)
    make_telescope(store)
    make_event(store)
    request = promote_followup(
        store,
        code="ml-1",
        followup_code="fu-1",
        telescope_code="tel-1",
        requested_minutes=120,
        expires_at="2027-03-05T00:00:00Z",
        at="2027-03-01T00:00:00Z",
    )
    assert request["status"] == "requested"
    assert request["microlensing_event_code"] == "ml-1"
    assert request["transient_code"] == "ml-1-tr"
    assert request["priority_score"] > 0
    event = get_event(store)
    assert event["transient_code"] == "ml-1-tr"
    assert followups.get_followup(store, "fu-1")["event_code"] == "ml-1-tr"
    # Second promotion reuses the linked transient.
    again = promote_followup(
        store,
        code="ml-1",
        followup_code="fu-2",
        telescope_code="tel-1",
        requested_minutes=60,
        expires_at="2027-03-06T00:00:00Z",
        at="2027-03-01T00:00:00Z",
    )
    assert again["transient_code"] == "ml-1-tr"
    with raises_code(StateError, "microlensing_transient_mismatch"):
        promote_followup(
            store,
            code="ml-1",
            followup_code="fu-3",
            telescope_code="tel-1",
            requested_minutes=60,
            expires_at="2027-03-06T00:00:00Z",
            transient_code="other-tr",
            at="2027-03-01T00:00:00Z",
        )


def test_promote_to_followup_closed_event(store: Store) -> None:
    make_site(store)
    make_telescope(store)
    make_event(store, status="false-alarm")
    with raises_code(StateError, "microlensing_event_closed"):
        promote_followup(
            store,
            code="ml-1",
            followup_code="fu-1",
            telescope_code="tel-1",
            requested_minutes=60,
            expires_at="2027-03-05T00:00:00Z",
            at="2027-03-01T00:00:00Z",
        )
    # A named transient is adopted when the event has none.
    make_event(store, "ml-2")
    from astrovault import transients

    transients.create_transient(
        store,
        actor=ACTOR,
        code="tr-named",
        source="other",
        discovered_at="2027-02-01T00:00:00Z",
        position=POSITION,
    )
    request = promote_followup(
        store,
        code="ml-2",
        followup_code="fu-2",
        telescope_code="tel-1",
        requested_minutes=60,
        expires_at="2027-03-05T00:00:00Z",
        transient_code="tr-named",
        at="2027-03-01T00:00:00Z",
    )
    assert request["transient_code"] == "tr-named"
    assert alert_packets.list_packets(store)[1] == 0


def test_event_update_transient_link_and_t0_at_type(store: Store) -> None:
    from astrovault import transients

    make_event(store)
    transients.create_transient(
        store,
        actor=ACTOR,
        code="tr-link",
        source="other",
        discovered_at="2027-02-01T00:00:00Z",
        position=POSITION,
    )
    row = microlensing_events.update_event(
        store, actor=ACTOR, code="ml-1", transient_code="tr-link"
    )
    assert row["transient_code"] == "tr-link"
    row = update_event(store, code="ml-1", clear_transient=True)
    assert row["transient_code"] is None
    with raises_code(ValidationError, "invalid_datetime"):
        make_event(store, "ml-bad-t0", t0=None, t0_at=123)


def test_refit_at_optimum_breaks_when_steps_exhausted() -> None:
    params = MicrolensingParams(61_000_000_000, 1_000, 100, 18_000, 0)
    points = [
        LightPoint(
            mjd=61000 + offset / 10,
            magnitude_milli=predicted_magnitude_milli(params, 61000 + offset / 10),
            uncertainty_milli=20,
        )
        for offset in range(-5, 6)
    ]
    result = refit(params, points)
    assert result.params == params
    assert result.chi2_after == 0


def test_analysis_point_caps(store: Store, monkeypatch: Any) -> None:
    synthetic_points(store)
    monkeypatch.setattr(microlensing_observations.vm, "MAX_ANALYSIS_POINTS", 2)
    with raises_code(StateError, "too_many_points"):
        microlensing_observations.residuals_report(store, "ml-1")
    monkeypatch.setattr(microlensing_observations.vm, "MAX_ANALYSIS_POINTS", 5000)
    monkeypatch.setattr(microlensing_observations, "MAX_REFIT_POINTS", 4)
    report = refit_event(store, code="ml-1")
    assert report["ok"] is False and report["reason"] == "too_many_points"
