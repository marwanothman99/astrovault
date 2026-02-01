"""Spectral features: exact redshift/Doppler derivation and CRUD.

Hand oracles: 5000 -> 5050 angstrom is z = 0.01 exactly, so
v = 0.01c = 2997924.58 m/s. H-alpha 6562.819 at z = 0.1 sits at
7219.101 angstrom (rounded to the milli-angstrom stored).

Velocity oracles: a one-percent shift is exactly one percent
of the speed of light, and a one-angstrom shift at five
thousand angstrom is two ten-thousandths of it.  Both are
computed from the exact SI constant, so these tests would
catch a rounded c sneaking into the derivation.  Sign
conventions are pinned in both directions -- redshifted
emission and blueshifted absorption -- because a sign flip
is the easiest spectroscopy bug to ship and the hardest to
notice in a table of plausible numbers.
"""

from astrovault.errors import NotFoundError, StateError, ValidationError
from astrovault.spectral_features import (
    delete_feature,
    doppler_milli_m_s,
    get_feature,
    list_features,
    record_feature,
    redshift_micro,
    update_feature,
)
from astrovault.store import Store
from tests.conftest import ACTOR, raises_code
from tests.spectroscopy_seed import insert_product


def test_exact_derivation_helpers() -> None:
    assert redshift_micro(5_050_000, 5_000_000) == 10_000
    assert doppler_milli_m_s(5_050_000, 5_000_000) == 2_997_924_580
    assert redshift_micro(7_219_101, 6_562_819) == 100_000
    assert redshift_micro(4_950_000, 5_000_000) == -10_000
    assert doppler_milli_m_s(4_950_000, 5_000_000) == -2_997_924_580
    assert redshift_micro(5_000_000, 5_000_000) == 0


def test_record_feature_derives_and_enriches(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    insert_product(store)
    feature = record_feature(
        store,
        actor=ACTOR,
        target_code="m31",
        product_code="spec-prod-1",
        instrument_code="spec-1",
        observed_at="2027-03-01T21:00:00Z",
        wavelength_angstrom="5050",
        rest_wavelength_angstrom="5000",
        kind="emission",
        element="[O III]",
        equivalent_width_angstrom="-12.5",
        fwhm_angstrom="2.25",
        snr="18.5",
    )
    assert feature["redshift_micro"] == 10_000 and feature["redshift"] == "0.01"
    assert feature["velocity_milli_m_s"] == 2_997_924_580
    assert feature["velocity_m_s"] == "2997924.58"
    assert feature["equivalent_width_milli_angstrom"] == -12_500
    assert feature["fwhm_angstrom"] == "2.25" and feature["snr"] == "18.5"
    assert get_feature(store, int(feature["id"]))["element"] == "[O III]"
    unidentified = record_feature(
        store,
        actor=ACTOR,
        target_code="hd1",
        wavelength_milli_angstrom=5_875_621,
        kind="absorption",
    )
    assert unidentified["redshift"] is None and unidentified["velocity_m_s"] is None
    assert unidentified["rest_wavelength_angstrom"] is None


def test_record_feature_refusals(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    with raises_code(ValidationError, "provenance_required"):
        record_feature(store, actor=ACTOR, wavelength_angstrom="5000", kind="emission")
    with raises_code(NotFoundError, "target_not_found"):
        record_feature(
            store,
            actor=ACTOR,
            target_code="ghost-1",
            wavelength_angstrom="5000",
            kind="emission",
        )
    with raises_code(NotFoundError, "product_not_found"):
        record_feature(
            store,
            actor=ACTOR,
            product_code="ghost-1",
            wavelength_angstrom="5000",
            kind="emission",
        )
    with raises_code(StateError, "instrument_not_spectrograph"):
        record_feature(
            store,
            actor=ACTOR,
            target_code="hd1",
            instrument_code="cam-1",
            wavelength_angstrom="5000",
            kind="emission",
        )
    with raises_code(ValidationError, "invalid_choice"):
        record_feature(
            store,
            actor=ACTOR,
            target_code="hd1",
            wavelength_angstrom="5000",
            kind="p-cygni",
        )
    with raises_code(ValidationError, "redshift_out_of_range"):
        record_feature(
            store,
            actor=ACTOR,
            target_code="hd1",
            wavelength_angstrom="90000",
            rest_wavelength_angstrom="1000",
            kind="emission",
        )
    with raises_code(ValidationError, "out_of_range"):
        record_feature(
            store,
            actor=ACTOR,
            target_code="hd1",
            wavelength_angstrom="5000",
            kind="emission",
            fwhm_milli_angstrom=0,
        )


def test_update_feature_recomputes_derived(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    feature = record_feature(
        store,
        actor=ACTOR,
        target_code="m31",
        wavelength_angstrom="5050",
        rest_wavelength_angstrom="5000",
        kind="emission",
        element="[O III]",
    )
    feature_id = int(feature["id"])
    corrected = update_feature(
        store, actor=ACTOR, feature_id=feature_id, wavelength_angstrom="5100"
    )
    assert corrected["redshift_micro"] == 20_000
    assert corrected["velocity_milli_m_s"] == 5_995_849_160
    reidentified = update_feature(
        store,
        actor=ACTOR,
        feature_id=feature_id,
        rest_wavelength_angstrom="5100",
        element="H-beta",
        kind="absorption",
        snr_milli=9000,
        notes="revised",
    )
    assert reidentified["redshift_micro"] == 0 and reidentified["snr"] == "9"
    cleared = update_feature(store, actor=ACTOR, feature_id=feature_id, clear_rest_wavelength=True)
    assert cleared["rest_wavelength_milli_angstrom"] is None
    assert cleared["redshift_micro"] is None and cleared["velocity_milli_m_s"] is None
    with raises_code(ValidationError, "ambiguous_quantity"):
        update_feature(
            store,
            actor=ACTOR,
            feature_id=feature_id,
            rest_wavelength_angstrom="5000",
            clear_rest_wavelength=True,
        )
    with raises_code(ValidationError, "no_changes"):
        update_feature(store, actor=ACTOR, feature_id=feature_id)
    deleted = delete_feature(store, actor=ACTOR, feature_id=feature_id)
    assert deleted["id"] == feature_id
    with raises_code(NotFoundError, "feature_not_found"):
        get_feature(store, feature_id)


def test_list_features_filters(spectroscopy_store: Store) -> None:
    store = spectroscopy_store
    insert_product(store)
    record_feature(
        store,
        actor=ACTOR,
        target_code="m31",
        wavelength_angstrom="5006.843",
        kind="emission",
        element="[O III]",
    )
    record_feature(
        store,
        actor=ACTOR,
        target_code="m31",
        product_code="spec-prod-1",
        instrument_code="spec-1",
        wavelength_angstrom="6562.819",
        kind="emission",
        element="H-alpha",
    )
    record_feature(
        store,
        actor=ACTOR,
        target_code="hd1",
        wavelength_angstrom="5895.924",
        kind="absorption",
        element="Na I D",
    )
    rows, total = list_features(store, target_code="m31")
    assert total == 2 and rows[0]["element"] == "[O III]"
    rows, total = list_features(store, kind="absorption")
    assert total == 1 and rows[0]["target_code"] == "hd1"
    rows, total = list_features(store, element="H-alpha", product_code="spec-prod-1")
    assert total == 1
    rows, total = list_features(
        store,
        instrument_code="spec-1",
        min_wavelength_milli_angstrom=6_000_000,
        max_wavelength_milli_angstrom=7_000_000,
    )
    assert total == 1
    with raises_code(NotFoundError, "target_not_found"):
        list_features(store, target_code="ghost-1")
    with raises_code(NotFoundError, "product_not_found"):
        list_features(store, product_code="ghost-1")
    with raises_code(NotFoundError, "instrument_not_found"):
        list_features(store, instrument_code="ghost-1")
    with raises_code(ValidationError, "invalid_choice"):
        list_features(store, kind="p-cygni")
