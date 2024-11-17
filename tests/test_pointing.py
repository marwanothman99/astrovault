"""Pointing models, observations, residuals, and the RMS report."""

from astrovault import pointing, pointing_observations, pointing_reports
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.store import Store
from tests.conftest import ACTOR, call_with, make_target, raises_code

MODEL = {
    "code": "pm-1",
    "telescope_code": "tel-1",
    "azimuth_offset": "0.001",
    "altitude_offset": "-0.0002",
    "collimation": "0.0005",
    "flexure_sin": "0.001",
}


def make_model(store: Store, code: str | None = None, **overrides: object) -> dict:
    if code is not None:
        overrides["code"] = code
    return call_with(store, pointing.create_model, MODEL, overrides)


def observe(store: Store, **overrides: object) -> dict:
    defaults = {
        "model_code": "pm-1",
        "recorded_at": "2027-03-01T20:00:00Z",
        "commanded_alt": "45",
        "commanded_az": "180",
        "measured_alt": "45.001",
        "measured_az": "180",
    }
    return call_with(store, pointing_observations.record_observation, defaults, overrides)


def test_model_creation_versions_and_terms(assets: Store) -> None:
    model = make_model(assets)
    assert model["version"] == 1 and model["status"] == "draft"
    assert model["azimuth_offset_microdeg"] == 1000 and model["azimuth_offset_deg"] == "0.001"
    assert model["altitude_offset_microdeg"] == -200
    assert model["flexure_cos_microdeg"] == 0
    second = make_model(assets, "pm-2")
    assert second["version"] == 2
    explicit = make_model(assets, "pm-5", version=5)
    assert explicit["version"] == 5
    with raises_code(ConflictError, "pointing_version_not_increasing"):
        make_model(assets, "pm-3", version=3)
    with raises_code(ConflictError, "pointing_model_exists"):
        make_model(assets)
    with raises_code(NotFoundError, "telescope_not_found"):
        make_model(assets, "pm-x", telescope_code="ghost-1")
    with raises_code(ValidationError, "out_of_range"):
        make_model(assets, "pm-y", azimuth_offset="10.000001")
    rows, total = pointing.list_models(assets, telescope_code="tel-1")
    assert total == 3 and [row["code"] for row in rows] == ["pm-1", "pm-2", "pm-5"]


def test_activation_supersedes_atomically_and_rolls_back(assets: Store) -> None:
    make_model(assets)
    make_model(assets, "pm-2")
    with raises_code(NotFoundError, "pointing_model_not_active"):
        pointing.active_model(assets, "tel-1")
    first = pointing.activate_model(assets, actor=ACTOR, code="pm-1")
    assert first["status"] == "active" and first["superseded_code"] is None
    with raises_code(StateError, "pointing_model_already_active"):
        pointing.activate_model(assets, actor=ACTOR, code="pm-1")
    second = pointing.activate_model(assets, actor=ACTOR, code="pm-2")
    assert second["superseded_code"] == "pm-1"
    assert pointing.get_model(assets, "pm-1")["status"] == "superseded"
    assert pointing.active_model(assets, "tel-1")["code"] == "pm-2"
    # Rollback: re-activating the superseded model supersedes pm-2.
    pointing.activate_model(assets, actor=ACTOR, code="pm-1")
    assert pointing.active_model(assets, "tel-1")["code"] == "pm-1"
    assert pointing.get_model(assets, "pm-2")["status"] == "superseded"
    retired = pointing.supersede_model(assets, actor=ACTOR, code="pm-1")
    assert retired["status"] == "superseded"
    with raises_code(StateError, "pointing_model_superseded"):
        pointing.supersede_model(assets, actor=ACTOR, code="pm-1")
    with raises_code(NotFoundError, "telescope_not_found"):
        pointing.active_model(assets, "ghost-1")


def test_corrected_pointing_hand_computed(assets: Store) -> None:
    model = make_model(assets)
    # alt 30: flexure_sin 1000 * sin(30)=500; alt offset -200 -> +300.
    # az: offset 1000 + collimation 500 -> +1500 micro-degrees.
    corrected = pointing_observations.corrected_pointing(
        model, altitude_microdeg=30_000_000, azimuth_microdeg=359_999_900
    )
    assert corrected["corrected_alt_microdeg"] == 30_000_300
    assert corrected["corrected_az_microdeg"] == 1400  # wraps past 360
    assert corrected["corrected_alt_deg"] == "30.0003"


def test_observation_residuals_hand_computed(assets: Store) -> None:
    make_model(assets)
    make_target(assets)
    # Pure altitude offset 0.001 deg = 3.6 arcsec exactly.
    obs = observe(assets, target_code="m31")
    assert obs["residual_milli_arcsec"] == 3600 and obs["residual_arcsec"] == "3.6"
    # Pure azimuth offset 0.001 deg on the horizon = 3.6 arcsec.
    obs = observe(
        assets,
        recorded_at="2027-03-01T20:05:00Z",
        commanded_alt="0",
        commanded_az="10",
        measured_alt="0",
        measured_az="10.001",
    )
    assert obs["residual_milli_arcsec"] == 3600
    # Identical positions: zero residual.
    obs = observe(assets, recorded_at="2027-03-01T20:10:00Z", measured_alt="45")
    assert obs["residual_milli_arcsec"] == 0
    rows, total = pointing_observations.list_observations(assets, model_code="pm-1")
    assert total == 3 and rows[0]["target_code"] == "m31"


def test_observation_refusals(assets: Store) -> None:
    make_model(assets)
    with raises_code(ValidationError, "out_of_range"):
        observe(assets, commanded_alt="90.000001")
    with raises_code(ValidationError, "out_of_range"):
        observe(assets, commanded_az="360")
    with raises_code(ValidationError, "out_of_range"):
        observe(assets, measured_alt="-1")
    with raises_code(NotFoundError, "target_not_found"):
        observe(assets, target_code="ghost-1")
    pointing.supersede_model(assets, actor=ACTOR, code="pm-1")
    with raises_code(StateError, "pointing_model_superseded"):
        observe(assets)


def test_rms_report_hand_computed(assets: Store) -> None:
    make_model(assets)
    empty = pointing_reports.pointing_report(assets, model_code="pm-1")
    assert empty["observation_count"] == 0 and empty["accepted"] is False
    assert empty["rms_milli_arcsec"] is None
    # Residuals 3600 and 7200 milli-arcsec:
    # RMS = sqrt((3600^2 + 7200^2)/2) = sqrt(32,400,000) = 5692.099... -> 5692
    observe(assets)
    observe(assets, recorded_at="2027-03-01T20:05:00Z", measured_alt="45.002")
    report = pointing_reports.pointing_report(assets, model_code="pm-1")
    assert report["observation_count"] == 2
    assert report["rms_milli_arcsec"] == 5692 and report["rms_arcsec"] == "5.692"
    assert report["mean_milli_arcsec"] == 5400 and report["max_milli_arcsec"] == 7200
    assert report["accepted"] is False  # default threshold 5000
    relaxed = pointing_reports.pointing_report(
        assets, model_code="pm-1", acceptance_rms_milli_arcsec=5692
    )
    assert relaxed["accepted"] is True
    assert pointing_reports.rms_milli_arcsec([3000, 4000]) == 3536  # sqrt(12.5e6)=3535.53
    assert pointing_reports.rms_milli_arcsec([5000]) == 5000
    with raises_code(ValidationError, "insufficient_data"):
        pointing_reports.rms_milli_arcsec([])
    with raises_code(NotFoundError, "pointing_model_not_found"):
        pointing_reports.pointing_report(assets, model_code="ghost-1")
