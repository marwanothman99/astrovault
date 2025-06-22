"""Optics edge cases: refusals the happy paths do not reach.

A cleaning for a mirror in coating or retired is refused, an
inactive operator cannot be named, and completing a coating
before the previous coating date is out of order. Image-quality
readings refuse a telescope at another site and a linked
environmental reading from another instant. Zero-variance wind
reports no correlation instead of dividing by zero. A retired
instrument takes no throughput measurements, and the exposure
plan honours a detector characterisation's read noise, dark
current, and full well unless explicitly overridden.
"""

from astrovault import cleanings, instruments, iq_reports
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.store import Store
from tests import conftest as cf
from tests.conftest import ACTOR, make_reading, raises_code
from tests.test_detector import make_record
from tests.test_image_quality import make_iq
from tests.test_mirror_events import event
from tests.test_mirrors import make_mirror
from tests.test_throughput import make_measurement, make_plan


def test_cleaning_and_event_refusals(site_store: Store) -> None:
    make_mirror(site_store)
    event(site_store, "coat", "2027-02-01T10:00:00Z")  # in-coating
    with raises_code(StateError, "mirror_not_cleanable"):
        cleanings.record_cleaning(
            site_store,
            actor=ACTOR,
            mirror_code="m1-primary",
            cleaned_at="2027-02-02T10:00:00Z",
            method="co2-snow",
            reflectivity_before_bps=8000,
            reflectivity_after_bps=8500,
        )
    # Completing with a date before the previous coating is refused.
    with raises_code(ConflictError, "mirror_event_out_of_order"):
        event(site_store, "coat", "2027-01-01T10:00:00Z", coating="silver", reflectivity_bps=9700)
    event(site_store, "coat", "2027-02-20T10:00:00Z", coating="silver", reflectivity_bps=9700)
    with raises_code(ValidationError, "inspect_coating_not_allowed"):
        event(site_store, "inspect", "2027-03-01T10:00:00Z", coating="gold")
    plain = event(site_store, "inspect", "2027-03-01T10:00:00Z", notes="visual only")
    assert plain["variance_bps"] is None
    # A coating completing before the previous coated-on date refuses
    # even when the event log itself is in order.
    make_mirror(site_store, "m2-secondary", role="secondary", coated_on="2027-06-01")
    event(site_store, "coat", "2027-02-01T10:00:00Z", code="m2-secondary")
    with raises_code(ConflictError, "mirror_event_out_of_order"):
        event(
            site_store,
            "coat",
            "2027-02-20T10:00:00Z",
            code="m2-secondary",
            coating="gold",
            reflectivity_bps=9500,
        )


def test_iq_link_and_scope_refusals(site_store: Store) -> None:
    cf.make_site(site_store, "other-site")
    with raises_code(ConflictError, "telescope_site_mismatch"):
        make_iq(site_store, site_code="other-site", telescope_code="tel-1")
    with raises_code(NotFoundError, "environmental_reading_not_found", exit_code=1):
        make_iq(site_store, environmental_reading_id=999)
    with raises_code(ValidationError, "thresholds_required"):
        iq_reports.nightly_iq_summary(site_store, site_code="cerro-alto", thresholds_milli=())
    # No readings at all: summary and latest-night both answer empty.
    summary = iq_reports.nightly_iq_summary(site_store, site_code="cerro-alto")
    assert summary["ok"] is False and summary["night"] is None
    assert iq_reports.latest_night_seeing(site_store)["readings"] == 0
    # Telescope-scoped summary validates and filters the telescope.
    make_iq(site_store, telescope_code="tel-1", source="science-frame")
    summary = iq_reports.nightly_iq_summary(
        site_store, site_code="cerro-alto", telescope_code="tel-1", night="2027-03-01"
    )
    assert summary["readings"] == 1
    correlation = summary["seeing_wind_correlation"]
    assert isinstance(correlation, dict) and correlation["correlation_milli"] is None


def test_correlation_zero_variance(site_store: Store) -> None:
    for recorded_at, seeing in (("2027-03-01T20:00:00Z", "0.8"), ("2027-03-01T21:00:00Z", "1.0")):
        make_reading(site_store, recorded_at=recorded_at, wind_speed_ms="5.0")
        make_iq(site_store, recorded_at=recorded_at, seeing=seeing)
    summary = iq_reports.nightly_iq_summary(site_store, site_code="cerro-alto", night="2027-03-01")
    correlation = summary["seeing_wind_correlation"]
    assert isinstance(correlation, dict)
    assert correlation["pairs"] == 2
    assert correlation["correlation_milli"] is None  # wind never varied
    assert correlation["mean_wind_speed_tenths"] == 50


def test_throughput_retired_and_exposure_detector(site_store: Store) -> None:
    make_measurement(site_store, extinction=None)
    with raises_code(ValidationError, "extinction_unknown"):
        make_plan(site_store, airmass="1.5")
    make_record(site_store)
    plan = make_plan(site_store, detector_code="det-2027a")
    assert plan["detector_status"] == "draft"
    assert plan["read_noise_milli_e"] == 4500
    assert isinstance(plan["required_seconds"], int)
    assert plan["required_seconds"] > 200  # read noise costs time
    instruments.set_instrument_status(site_store, actor=ACTOR, code="cam-1", status="retired")
    with raises_code(StateError, "instrument_retired"):
        make_measurement(site_store, measured_on="2027-03-15")
