"""Identification, redshift median/outliers, Doppler, RV bridge.
The redshift oracles use ratios chosen to be exact in
micro-units -- a hundredth, two hundredths -- so the median
and outlier arithmetic can be verified without a calculator.
The identification cases pin ranking order, not just
membership: delta first, intensity as tiebreak, species as
the final deterministic key.  A ranking change that keeps
the same candidate set but reorders it is a behaviour change
operators will notice, and these tests treat it as one.
"""

from astrovault.errors import NotFoundError, StateError, ValidationError
from astrovault.feature_analysis import doppler_feature, record_feature_rv, redshift_estimate
from astrovault.feature_identify import identify_feature
from astrovault.lamp_lines import seed_reference_lines
from astrovault.spectral_features import record_feature
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code
from tests.spectroscopy_seed import insert_product


def _feature(store: Store, observed: str, rest: str, **overrides: object) -> dict:
    values: dict[str, object] = {
        "target_code": "m31",
        "wavelength_angstrom": observed,
        "rest_wavelength_angstrom": rest,
        "kind": "emission",
    }
    values.update(overrides)
    return record_feature(store, actor=ACTOR, **values)  # type: ignore[arg-type]


def test_identify_at_assumed_redshift(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    # H-alpha 6562.819 at z=0.1 is observed at 7219.101.
    report = identify_feature(
        store,
        wavelength_angstrom="7219.101",
        assumed_redshift_micro=100_000,
        tolerance_milli_angstrom=2000,
    )
    candidates = report["candidates"]
    assert isinstance(candidates, list) and candidates
    top = candidates[0]
    assert top["species"] == "H-alpha" and top["source"] == "astro-reference"
    assert top["delta_milli_angstrom"] == 0
    assert top["implied_redshift_micro"] == 100_000
    assert report["truncated"] is False


def test_identify_lamp_lines_and_ranking(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    seed_reference_lines(store, actor=ACTOR, lamp_type="Ne")
    report = identify_feature(
        store,
        wavelength_milli_angstrom=5_852_488,
        lamp_type="Ne",
        tolerance_milli_angstrom=100,
    )
    candidates = report["candidates"]
    assert isinstance(candidates, list) and len(candidates) == 1
    assert candidates[0]["species"] == "Ne I"
    assert candidates[0]["source"] == "lamp-line:reference"
    assert candidates[0]["lamp_line_id"] is not None
    # Na I D doublet: observed nearer the 5895.924 component.
    doublet = identify_feature(store, wavelength_angstrom="5894", tolerance_milli_angstrom=6000)
    ranked = doublet["candidates"]
    assert isinstance(ranked, list)
    sodium = [c for c in ranked if c["species"] == "Na I D"]
    assert [c["catalogue_wavelength_milli_angstrom"] for c in sodium] == [5_895_924, 5_889_950]
    limited = identify_feature(
        store, wavelength_angstrom="5894", tolerance_milli_angstrom=6000, limit=1
    )
    assert limited["truncated"] is True and len(limited["candidates"]) == 1  # type: ignore[arg-type]
    feature = _feature(store, "6562.819", "6562.819", element="H-alpha")
    by_feature = identify_feature(store, feature_id=int(feature["id"]))
    assert by_feature["observed_wavelength_milli_angstrom"] == 6_562_819
    with raises_code(ValidationError, "ambiguous_quantity"):
        identify_feature(store, feature_id=1, wavelength_angstrom="5000")
    with raises_code(ValidationError, "blank_field"):
        identify_feature(store)
    with raises_code(ValidationError, "invalid_choice"):
        identify_feature(store, wavelength_angstrom="5000", lamp_type="thar")


def test_redshift_median_and_outliers(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    _feature(store, "5050", "5000", element="a")
    _feature(store, "6060", "6000", element="b")
    _feature(store, "4044", "4000", element="c")  # z=0.011, +1000 micro
    report = redshift_estimate(store, target_code="m31")
    assert report["redshift_micro"] == 10_000 and report["redshift"] == "0.01"
    assert report["outlier_count"] == 0 and report["ok"] is True
    strict = redshift_estimate(store, target_code="m31", tolerance_micro=999)
    assert strict["outlier_count"] == 1 and strict["ok"] is False
    features = strict["features"]
    assert isinstance(features, list)
    outlier = [f for f in features if f["outlier"]]
    assert outlier[0]["element"] == "c" and outlier[0]["deviation_micro"] == 1000
    # Even-count median is the exact mean of the middle pair.
    ids = [int(f["feature_id"]) for f in features if f["element"] in ("a", "b")]
    pair = redshift_estimate(store, feature_ids=ids)
    assert pair["redshift_micro"] == 10_000 and pair["feature_count"] == 2


def test_redshift_group_refusals_and_truncation(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    with raises_code(StateError, "no_features_with_rest_wavelength"):
        redshift_estimate(store, target_code="m31")
    with raises_code(ValidationError, "provenance_required"):
        redshift_estimate(store)
    with raises_code(NotFoundError, "target_not_found"):
        redshift_estimate(store, target_code="ghost-1")
    insert_product(store)
    with raises_code(StateError, "no_features_with_rest_wavelength"):
        redshift_estimate(store, product_code="spec-prod-1")
    with raises_code(NotFoundError, "product_not_found"):
        redshift_estimate(store, product_code="ghost-1")
    with raises_code(ValidationError, "no_features"):
        redshift_estimate(store, feature_ids=[])
    with raises_code(ValidationError, "too_many_features"):
        redshift_estimate(store, feature_ids=list(range(501)))
    bare = record_feature(
        store, actor=ACTOR, target_code="hd1", wavelength_angstrom="5000", kind="emission"
    )
    with raises_code(StateError, "feature_without_rest_wavelength"):
        redshift_estimate(store, feature_ids=[int(bare["id"])])
    stamp = "2027-01-01T00:00:00Z"
    with store.transaction():
        store.conn.executemany(
            "INSERT INTO spectral_features (target_code, wavelength_milli_angstrom,"
            " rest_wavelength_milli_angstrom, kind, created_at, updated_at)"
            " VALUES ('m31', 5050000, 5000000, 'emission', ?, ?)",
            [(stamp, stamp)] * 501,
        )
    truncated = redshift_estimate(store, target_code="m31")
    assert truncated["truncated"] is True and truncated["ok"] is False
    assert truncated["feature_count"] == 500


def test_doppler_feature(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    feature = _feature(store, "5001", "5000", target_code="hd1", element="test")
    report = doppler_feature(store, int(feature["id"]))
    # delta/rest = 0.0002, v = 59958.4916 m/s.
    assert report["velocity_milli_m_s"] == 59_958_492
    assert report["velocity_m_s"] == "59958.492"
    assert report["relativistic_correction_significant"] is False
    assert "non-relativistic" in str(report["formula"])
    bare = record_feature(
        store,
        actor=ACTOR,
        target_code="hd1",
        wavelength_angstrom="7219.101",
        kind="emission",
    )
    with raises_code(StateError, "rest_wavelength_required"):
        doppler_feature(store, int(bare["id"]))
    stated = doppler_feature(store, int(bare["id"]), rest_wavelength_angstrom="6562.819")
    assert stated["redshift_micro"] == 100_000
    assert stated["relativistic_correction_significant"] is True


def test_record_feature_rv_bridge(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    feature = _feature(
        store,
        "5001",
        "5000",
        target_code="hd1",
        instrument_code="spec-1",
        observed_at="2027-03-01T21:00:00Z",
    )
    result = record_feature_rv(
        store, actor=ACTOR, feature_id=int(feature["id"]), uncertainty_m_s="12.5"
    )
    observation = result["rv_observation"]
    assert isinstance(observation, dict)
    assert observation["velocity_milli_m_s"] == 59_958_492
    assert observation["uncertainty_milli_m_s"] == 12_500
    assert observation["target_code"] == "hd1"
    # Overrides supply what the feature lacks.
    bare = _feature(store, "5002", "5000", target_code="hd1")
    with raises_code(StateError, "instrument_required"):
        record_feature_rv(
            store, actor=ACTOR, feature_id=int(bare["id"]), uncertainty_milli_m_s=1000
        )
    with raises_code(StateError, "observed_at_required"):
        record_feature_rv(
            store,
            actor=ACTOR,
            feature_id=int(bare["id"]),
            uncertainty_milli_m_s=1000,
            instrument_code="spec-1",
        )
    overridden = record_feature_rv(
        store,
        actor=ACTOR,
        feature_id=int(bare["id"]),
        uncertainty_milli_m_s=1000,
        instrument_code="spec-1",
        observed_at="2027-03-02T21:00:00Z",
    )
    assert overridden["velocity_milli_m_s"] == 119_916_983
    insert_product(store)
    product_only = record_feature(
        store,
        actor=ACTOR,
        product_code="spec-prod-1",
        wavelength_angstrom="5001",
        rest_wavelength_angstrom="5000",
        kind="emission",
    )
    with raises_code(StateError, "feature_without_target"):
        record_feature_rv(
            store,
            actor=ACTOR,
            feature_id=int(product_only["id"]),
            uncertainty_milli_m_s=1000,
        )
    unidentified = record_feature(
        store, actor=ACTOR, target_code="hd1", wavelength_angstrom="5001", kind="emission"
    )
    with raises_code(StateError, "rest_wavelength_required"):
        record_feature_rv(
            store,
            actor=ACTOR,
            feature_id=int(unidentified["id"]),
            uncertainty_milli_m_s=1000,
        )
