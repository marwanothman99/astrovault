"""Spectroscopy edges: decreasing solutions, cubic fits, provenance.

Oracles are hand-computed in the comments; none of the expected
values below was produced by running the code under test.

Edge cases here are the ones a reviewer asks about after
the happy path passes: reversed dispersion, an overdetermined
cubic that still recovers exactly, bare and configured
solutions active side by side, drift against a superseded
baseline, a failed lamp returning to service, inclusive
window boundaries, product-only provenance, an even-count
median, a blueshifted identification, and a rest-wavelength
correction rewriting the derived velocity.  Each expected
value is hand-computed in its comment.  None of these cases
is exotic; all of them are Tuesday at a working observatory,
which is precisely why they are pinned.
"""

from astrovault import wavelength_solutions as ws
from astrovault.arc_lamps import record_lamp_usage, set_lamp_status
from astrovault.errors import StateError
from astrovault.feature_analysis import redshift_estimate
from astrovault.feature_identify import identify_feature
from astrovault.lamp_lines import add_lamp_line, list_lamp_lines, seed_reference_lines
from astrovault.spectral_features import record_feature, update_feature
from astrovault.store import Store
from astrovault.wavesol_apply import apply_solution, inverse_solution
from astrovault.wavesol_drift import solution_drift
from astrovault.wavesol_fit import fit_solution, list_solution_matches
from tests.conftest import ACTOR, raises_code
from tests.spectroscopy_seed import insert_exposure, insert_product, make_lamp
from tests.test_wavelength_solutions import make_solution


def test_decreasing_solution_apply_inverse_drift(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    # lambda = 8000 A - 1 A/pixel over 0..4000 pixels: a reversed
    # dispersion, as on a spectrograph read out blue-to-red.
    ws.create_solution(
        store,
        actor=ACTOR,
        code="ws-reversed",
        instrument_code="spec-1",
        config_code="cfg-spec",
        degree=1,
        coeff0_nano=8_000_000_000_000_000,
        coeff1_nano=-1_000_000_000_000,
        pixel_min_milli=0,
        pixel_max_milli=4_000_000,
    )
    ws.activate_solution(store, actor=ACTOR, code="ws-reversed")
    applied = apply_solution(store, "ws-reversed", pixel="1500")
    assert applied["wavelength_milli_angstrom"] == 6_500_000
    assert ws.get_solution(store, "ws-reversed")["dispersion_milli_angstrom_per_pixel"] == -1000
    inverted = inverse_solution(store, "ws-reversed", wavelength_angstrom="6500")
    assert inverted["pixel_milli"] == 1_500_000
    # Candidate shifted -0.5 A everywhere: drift is -500 mA.
    ws.create_solution(
        store,
        actor=ACTOR,
        code="ws-reversed-2",
        instrument_code="spec-1",
        config_code="cfg-spec",
        degree=1,
        coeff0_nano=7_999_500_000_000_000,
        coeff1_nano=-1_000_000_000_000,
        pixel_min_milli=0,
        pixel_max_milli=4_000_000,
    )
    report = solution_drift(store, "ws-reversed-2", tolerance_milli_angstrom=500)
    assert report["mean_shift_milli_angstrom"] == -500
    assert report["ok"] is True


def test_cubic_fit_recovers_exact_coefficients(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    # lambda(mA) = 3,000,000 + 500x + 0.01x^2 + 0.000001x^3, so
    # x=1000 -> 3,511,000 and x=4000 -> 5,224,000 by hand.
    matches = [
        (0, 3_000_000),
        (1_000_000, 3_511_000),
        (2_000_000, 4_048_000),
        (3_000_000, 4_617_000),
        (4_000_000, 5_224_000),
    ]
    fitted = fit_solution(
        store,
        actor=ACTOR,
        code="ws-cubic",
        instrument_code="spec-1",
        config_code="cfg-spec",
        degree=3,
        matches=matches,
    )
    assert fitted["coeff0_nano"] == 3_000_000_000_000_000
    assert fitted["coeff1_nano"] == 500_000_000_000
    assert fitted["coeff2_nano"] == 10_000_000
    assert fitted["coeff3_nano"] == 1000
    assert fitted["rms_milli_angstrom"] == 0
    # Five matches for four coefficients: overdetermined, yet exact.
    assert fitted["exact_fit"] is False
    rows, total = list_solution_matches(store, "ws-cubic")
    assert total == 5
    assert all(row["residual_milli_angstrom"] == 0 for row in rows)


def test_configless_and_configured_solutions_coexist(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    make_solution(store, "ws-configured")
    make_solution(store, "ws-bare", config_code=None)
    ws.activate_solution(store, actor=ACTOR, code="ws-configured")
    activated = ws.activate_solution(store, actor=ACTOR, code="ws-bare")
    # Different setups: activating the bare solution supersedes
    # nothing, and each lookup finds its own incumbent.
    assert activated["superseded_code"] is None
    assert (
        ws.active_solution(store, instrument_code="spec-1", config_code="cfg-spec")["code"]
        == "ws-configured"
    )
    assert ws.active_solution(store, instrument_code="spec-1")["code"] == "ws-bare"


def test_drift_against_superseded_solution(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    make_solution(store, "ws-old")
    ws.activate_solution(store, actor=ACTOR, code="ws-old")
    make_solution(store, "ws-new", coeff0_nano=4_000_100_000_000_000)
    ws.activate_solution(store, actor=ACTOR, code="ws-new")
    # The superseded solution is still a valid explicit baseline:
    # new minus old is +100 mA at every pixel.
    report = solution_drift(store, "ws-new", against_code="ws-old")
    assert report["against_code"] == "ws-old"
    assert ws.get_solution(store, "ws-old")["status"] == "superseded"
    assert report["mean_shift_milli_angstrom"] == 100
    assert report["ok"] is True


def test_failed_lamp_returns_through_spare(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    make_lamp(store, "thar-9")
    set_lamp_status(store, actor=ACTOR, code="thar-9", status="failed")
    set_lamp_status(store, actor=ACTOR, code="thar-9", status="spare")
    # A spare lamp cannot log usage until it is installed again.
    with raises_code(StateError, "lamp_not_installed"):
        record_lamp_usage(
            store, actor=ACTOR, code="thar-9", minutes=5, used_at="2027-02-01T01:00:00Z"
        )
    set_lamp_status(store, actor=ACTOR, code="thar-9", status="installed")
    logged = record_lamp_usage(
        store, actor=ACTOR, code="thar-9", minutes=5, used_at="2027-02-01T01:00:00Z"
    )
    assert logged["lamp_used_minutes"] == 5


def test_lamp_usage_exposure_must_match_instrument(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    make_lamp(store, "thar-2", instrument_code="spec-2")
    exposure_id = insert_exposure(store, "spec-1")
    with raises_code(StateError, "exposure_mismatch"):
        record_lamp_usage(
            store,
            actor=ACTOR,
            code="thar-2",
            minutes=3,
            used_at="2027-02-02T01:00:00Z",
            exposure_id=exposure_id,
        )


def test_lamp_line_window_boundaries_are_inclusive(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    for wavelength in ("5000", "5100", "5200"):
        add_lamp_line(
            store, actor=ACTOR, lamp_type="Ar", wavelength_angstrom=wavelength, species="Ar I"
        )
    rows, total = list_lamp_lines(
        store,
        lamp_type="Ar",
        source="custom",
        min_wavelength_milli_angstrom=5_100_000,
        max_wavelength_milli_angstrom=5_200_000,
    )
    assert total == 2
    assert [row["wavelength_milli_angstrom"] for row in rows] == [5_100_000, 5_200_000]


def test_product_only_features_group_redshift(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    product = insert_product(store)
    # Both features sit at z = 0.01 exactly (5050/5000, 6060/6000).
    record_feature(
        store,
        actor=ACTOR,
        product_code=product,
        wavelength_angstrom="5050",
        rest_wavelength_angstrom="5000",
        kind="emission",
        element="test line A",
    )
    record_feature(
        store,
        actor=ACTOR,
        product_code=product,
        wavelength_angstrom="6060",
        rest_wavelength_angstrom="6000",
        kind="emission",
        element="test line B",
    )
    estimate = redshift_estimate(store, product_code=product)
    assert estimate["redshift_micro"] == 10_000
    assert estimate["feature_count"] == 2
    assert estimate["ok"] is True


def test_even_count_median_is_exact_mean(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    # z = 0.01 and z = 0.02: the median of two ratios is their
    # mean, 0.015, and each deviates by 5000 micro-units.
    first = record_feature(
        store,
        actor=ACTOR,
        kind="emission",
        element="line one",
        target_code="m31",
        wavelength_angstrom="5050",
        rest_wavelength_angstrom="5000",
    )
    second = record_feature(
        store,
        actor=ACTOR,
        target_code="m31",
        wavelength_angstrom="5100",
        rest_wavelength_angstrom="5000",
        kind="emission",
        element="line two",
    )
    estimate = redshift_estimate(
        store,
        feature_ids=[int(str(first["id"])), int(str(second["id"]))],
        tolerance_micro=6000,
    )
    assert estimate["redshift_micro"] == 15_000
    assert estimate["ok"] is True


def test_identify_with_blueshift_assumption(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    # H-alpha rest 6562.819 A at z = -0.001 lands at 6556.256 A.
    feature = record_feature(
        store,
        actor=ACTOR,
        target_code="hd1",
        wavelength_angstrom="6556.256",
        kind="absorption",
        element="unknown",
    )
    result = identify_feature(
        store,
        feature_id=int(str(feature["id"])),
        assumed_redshift_micro=-1000,
        tolerance_milli_angstrom=1000,
    )
    candidates = result["candidates"]
    assert isinstance(candidates, list) and candidates
    assert candidates[0]["species"] == "H-alpha"
    assert candidates[0]["delta_milli_angstrom"] == 0


def test_identify_lamp_type_filter_excludes_astro(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    seed_reference_lines(store, actor=ACTOR, lamp_type="Ne")
    # 5852.488 A is the strongest declared neon line; with the
    # lamp-type filter only neon rows may compete.
    result = identify_feature(
        store, wavelength_angstrom="5852.488", lamp_type="Ne", tolerance_milli_angstrom=500
    )
    candidates = result["candidates"]
    assert isinstance(candidates, list) and candidates
    assert all(candidate["lamp_type"] == "Ne" for candidate in candidates)
    assert candidates[0]["delta_milli_angstrom"] == 0


def test_zero_equivalent_width_and_rest_correction(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    feature = record_feature(
        store,
        actor=ACTOR,
        target_code="hd1",
        wavelength_angstrom="5001",
        rest_wavelength_angstrom="5000",
        kind="emission",
        element="test line",
        equivalent_width_milli_angstrom=0,
        snr_milli=12_500,
    )
    assert feature["equivalent_width_milli_angstrom"] == 0
    assert feature["snr_milli"] == 12_500
    # Correcting the rest wavelength to 5000.5 A makes the ratio
    # 500/5,000,500 = 1/10001: z rounds to 100 micro and the
    # velocity to 29,976,248 milli-m/s, both by hand.
    corrected = update_feature(
        store,
        actor=ACTOR,
        feature_id=int(str(feature["id"])),
        rest_wavelength_angstrom="5000.5",
    )
    assert corrected["redshift_micro"] == 100
    assert corrected["velocity_milli_m_s"] == 29_976_248
