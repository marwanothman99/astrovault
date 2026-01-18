"""Spectral features: measured emission/absorption lines.

A feature is one measured line — observed wavelength, kind,
element/ion label, equivalent width, FWHM, SNR — attached to a
target and/or a data product, optionally naming the spectrograph
and instant. Wavelengths are exact milli-angstrom; equivalent
width keeps the sign the reduction reported (emission-negative
and emission-positive conventions both exist in the wild, and
silently flipping one would corrupt the other field's data);
FWHM and SNR are positive milli-units.

When a rest wavelength is stated, redshift and Doppler velocity
are derived at record time in exact integer arithmetic —
``z = observed/rest - 1`` in micro-units and the
non-relativistic ``v = c * (observed - rest) / rest`` in
milli-metres per second with the exact SI speed of light — and
stored beside the measurement, so listings never recompute (or
disagree about) the derivation. Correcting the observed or rest
wavelength by update recomputes both in the same transaction.
Provenance (target/product/instrument) is immutable: a feature
measured on the wrong target is deleted and re-recorded, not
quietly rehomed, because identifications may already cite it.
"""

from __future__ import annotations

from fractions import Fraction

from astrovault import registry_common as rc
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_spectroscopy as vs
from astrovault.errors import refuse
from astrovault.facility_common import optional_at
from astrovault.registry_common import fetch_by_id, insert_audited_row
from astrovault.spectroscopy_common import optional_wavelength, parse_wavelength, require_spectrograph
from astrovault.store import Row, Store


def redshift_micro(observed_milli: int, rest_milli: int) -> int:
    """Exact z = observed/rest - 1 in micro-units, half-even."""
    return vn.round_half_even_fraction(
        Fraction(observed_milli - rest_milli, rest_milli) * 1_000_000
    )


def doppler_milli_m_s(observed_milli: int, rest_milli: int) -> int:
    """Non-relativistic v = c * delta/rest in milli-m/s, exact.

    At large redshift this overstates the relativistic velocity;
    payloads that report it say which formula produced it.
    """
    return vn.round_half_even_fraction(
        Fraction(vs.SPEED_OF_LIGHT_M_S * 1000 * (observed_milli - rest_milli), rest_milli)
    )


def _derived(observed_milli: int, rest_milli: int | None) -> dict[str, object]:
    if rest_milli is None:
        return {"redshift_micro": None, "velocity_milli_m_s": None}
    redshift = redshift_micro(observed_milli, rest_milli)
    if not vs.MIN_REDSHIFT_MICRO <= redshift <= vs.MAX_REDSHIFT_MICRO:
        raise refuse(
            "redshift_out_of_range",
            f"redshift {vn.format_micro(redshift)} is outside the declared bounds",
        )
    return {
        "redshift_micro": redshift,
        "velocity_milli_m_s": doppler_milli_m_s(observed_milli, rest_milli),
    }


def enrich_feature(row: Row) -> Row:
    """Decimal text beside every exact milli/micro quantity."""
    row["wavelength_angstrom"] = vn.format_milli(int(row["wavelength_milli_angstrom"]))
    rest = row["rest_wavelength_milli_angstrom"]
    row["rest_wavelength_angstrom"] = vn.format_milli(int(rest)) if rest is not None else None
    for milli_field, text_field in (
        ("equivalent_width_milli_angstrom", "equivalent_width_angstrom"),
        ("fwhm_milli_angstrom", "fwhm_angstrom"),
        ("snr_milli", "snr"),
        ("velocity_milli_m_s", "velocity_m_s"),
    ):
        value = row[milli_field]
        row[text_field] = vn.format_milli(int(value)) if value is not None else None
    redshift = row["redshift_micro"]
    row["redshift"] = vn.format_micro(int(redshift)) if redshift is not None else None
    return row


def _optional_milli(
    decimal: str | int | None,
    milli: int | None,
    field: str,
    *,
    minimum: int,
    maximum: int,
) -> int | None:
    if decimal is None and milli is None:
        return None
    return vn.parse_exact_bounded(
        decimal, milli, vn.parse_decimal_milli, field, minimum=minimum, maximum=maximum
    )


def record_feature(
    store: Store,
    *,
    actor: str,
    target_code: str | None = None,
    product_code: str | None = None,
    instrument_code: str | None = None,
    observed_at: str | None = None,
    wavelength_angstrom: str | int | None = None,
    wavelength_milli_angstrom: int | None = None,
    rest_wavelength_angstrom: str | int | None = None,
    rest_wavelength_milli_angstrom: int | None = None,
    kind: str,
    element: str = "",
    equivalent_width_angstrom: str | int | None = None,
    equivalent_width_milli_angstrom: int | None = None,
    fwhm_angstrom: str | int | None = None,
    fwhm_milli_angstrom: int | None = None,
    snr: str | int | None = None,
    snr_milli: int | None = None,
    notes: str = "",
) -> Row:
    """Record one measured spectral feature, audited.

    At least one of target/product must name where the line was
    measured; a named instrument must be a live spectrograph.
    """
    actor = vt.require_actor(actor)
    target_code = vt.optional_code(target_code, "target_code")
    product_code = vt.optional_code(product_code, "product_code")
    instrument_code = vt.optional_code(instrument_code, "instrument_code")
    if target_code is None and product_code is None:
        raise refuse(
            "provenance_required",
            "a spectral feature needs a target, a product, or both",
        )
    observed = parse_wavelength(wavelength_angstrom, wavelength_milli_angstrom)
    rest = optional_wavelength(
        rest_wavelength_angstrom, rest_wavelength_milli_angstrom, "rest_wavelength_angstrom"
    )
    values: dict[str, object] = {
        "target_code": target_code,
        "product_code": product_code,
        "instrument_code": instrument_code,
        "observed_at": optional_at(observed_at, "observed_at"),
        "wavelength_milli_angstrom": observed,
        "rest_wavelength_milli_angstrom": rest,
        "kind": vt.require_choice(kind, vs.FEATURE_KINDS, "kind"),
        "element": vt.optional_text(element, "element", max_length=100),
        "equivalent_width_milli_angstrom": _optional_milli(
            equivalent_width_angstrom,
            equivalent_width_milli_angstrom,
            "equivalent_width_angstrom",
            minimum=-vs.MAX_EQUIVALENT_WIDTH_MILLI_ANGSTROM,
            maximum=vs.MAX_EQUIVALENT_WIDTH_MILLI_ANGSTROM,
        ),
        "fwhm_milli_angstrom": _optional_milli(
            fwhm_angstrom,
            fwhm_milli_angstrom,
            "fwhm_angstrom",
            minimum=1,
            maximum=vs.MAX_FWHM_MILLI_ANGSTROM,
        ),
        "snr_milli": _optional_milli(snr, snr_milli, "snr", minimum=1, maximum=vs.MAX_SNR_MILLI),
        **_derived(observed, rest),
        "notes": vt.optional_text(notes, "notes"),
    }
    with store.transaction():
        if target_code is not None:
            store.fetch("targets", target_code, "target")
        if product_code is not None:
            store.fetch("data_products", product_code, "product")
        if instrument_code is not None:
            require_spectrograph(store, instrument_code, "spectral features")
        row = insert_audited_row(
            store,
            "spectral_features",
            values,
            actor,
            "feature.record",
            target=target_code,
            product=product_code,
            wavelength_milli_angstrom=observed,
            kind=values["kind"],
            element=values["element"],
        )
        return enrich_feature(row)


def get_feature(store: Store, feature_id: int) -> Row:
    """One feature by id, with decimal text beside exact units."""
    return enrich_feature(
        fetch_by_id(store, "spectral_features", vn.require_id(feature_id, "id"), "feature")
    )


def list_features(
    store: Store,
    *,
    target_code: str | None = None,
    product_code: str | None = None,
    instrument_code: str | None = None,
    kind: str | None = None,
    element: str | None = None,
    min_wavelength_milli_angstrom: int | None = None,
    max_wavelength_milli_angstrom: int | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    """Paged features in wavelength order, filterable.

    Named target/product/instrument filters must exist, so a
    typo is not-found rather than an empty spectrum.
    """
    target_code = vt.optional_code(target_code, "target_code")
    if target_code is not None:
        store.fetch("targets", target_code, "target")
    product_code = vt.optional_code(product_code, "product_code")
    if product_code is not None:
        store.fetch("data_products", product_code, "product")
    instrument_code = vt.optional_code(instrument_code, "instrument_code")
    if instrument_code is not None:
        store.fetch("instruments", instrument_code, "instrument")
    minimum = vn.optional_int(
        min_wavelength_milli_angstrom,
        "min_wavelength_milli_angstrom",
        minimum=vs.MIN_WAVELENGTH_MILLI_ANGSTROM,
        maximum=vs.MAX_WAVELENGTH_MILLI_ANGSTROM,
    )
    maximum = vn.optional_int(
        max_wavelength_milli_angstrom,
        "max_wavelength_milli_angstrom",
        minimum=vs.MIN_WAVELENGTH_MILLI_ANGSTROM,
        maximum=vs.MAX_WAVELENGTH_MILLI_ANGSTROM,
    )
    rows, total = rc.paged_table(
        store,
        "spectral_features",
        equals={
            "target_code": target_code,
            "product_code": product_code,
            "instrument_code": instrument_code,
            "kind": vt.optional_choice(kind, vs.FEATURE_KINDS, "kind"),
            "element": vt.require_text(element, "element", max_length=100) if element else None,
        },
        where="(:minimum IS NULL OR wavelength_milli_angstrom >= :minimum) "
        "AND (:maximum IS NULL OR wavelength_milli_angstrom <= :maximum)",
        params={"minimum": minimum, "maximum": maximum},
        order_by="wavelength_milli_angstrom, id",
        page=(limit, offset),
    )
    return [enrich_feature(row) for row in rows], total


def update_feature(
    store: Store,
    *,
    actor: str,
    feature_id: int,
    wavelength_angstrom: str | int | None = None,
    wavelength_milli_angstrom: int | None = None,
    rest_wavelength_angstrom: str | int | None = None,
    rest_wavelength_milli_angstrom: int | None = None,
    clear_rest_wavelength: bool = False,
    kind: str | None = None,
    element: str | None = None,
    equivalent_width_angstrom: str | int | None = None,
    equivalent_width_milli_angstrom: int | None = None,
    fwhm_angstrom: str | int | None = None,
    fwhm_milli_angstrom: int | None = None,
    snr: str | int | None = None,
    snr_milli: int | None = None,
    notes: str | None = None,
) -> Row:
    """Correct measurement fields; provenance is immutable.

    Changing either wavelength recomputes redshift and velocity
    in the same transaction; ``clear_rest_wavelength`` withdraws
    an identification and its derived values with it.
    """
    actor = vt.require_actor(actor)
    feature_id = vn.require_id(feature_id, "id")
    changes: dict[str, object] = {}
    if wavelength_angstrom is not None or wavelength_milli_angstrom is not None:
        changes["wavelength_milli_angstrom"] = parse_wavelength(
            wavelength_angstrom, wavelength_milli_angstrom
        )
    if clear_rest_wavelength and (
        rest_wavelength_angstrom is not None or rest_wavelength_milli_angstrom is not None
    ):
        raise refuse(
            "ambiguous_quantity",
            "give a rest wavelength or clear it, not both",
        )
    if clear_rest_wavelength:
        changes["rest_wavelength_milli_angstrom"] = None
    elif rest_wavelength_angstrom is not None or rest_wavelength_milli_angstrom is not None:
        changes["rest_wavelength_milli_angstrom"] = parse_wavelength(
            rest_wavelength_angstrom,
            rest_wavelength_milli_angstrom,
            "rest_wavelength_angstrom",
        )
    if kind is not None:
        changes["kind"] = vt.require_choice(kind, vs.FEATURE_KINDS, "kind")
    if element is not None:
        changes["element"] = vt.optional_text(element, "element", max_length=100)
    for field, decimal, milli, minimum, maximum in (
        (
            "equivalent_width_milli_angstrom",
            equivalent_width_angstrom,
            equivalent_width_milli_angstrom,
            -vs.MAX_EQUIVALENT_WIDTH_MILLI_ANGSTROM,
            vs.MAX_EQUIVALENT_WIDTH_MILLI_ANGSTROM,
        ),
        ("fwhm_milli_angstrom", fwhm_angstrom, fwhm_milli_angstrom, 1, vs.MAX_FWHM_MILLI_ANGSTROM),
        ("snr_milli", snr, snr_milli, 1, vs.MAX_SNR_MILLI),
    ):
        value = _optional_milli(decimal, milli, field, minimum=minimum, maximum=maximum)
        if value is not None:
            changes[field] = value
    rc.add_notes_change(changes, notes)
    rc.require_changes(changes)
    with store.transaction():
        row = fetch_by_id(store, "spectral_features", feature_id, "feature")
        if "wavelength_milli_angstrom" in changes or "rest_wavelength_milli_angstrom" in changes:
            observed = int(
                str(changes.get("wavelength_milli_angstrom", row["wavelength_milli_angstrom"]))
            )
            rest_value = changes.get(
                "rest_wavelength_milli_angstrom", row["rest_wavelength_milli_angstrom"]
            )
            changes.update(
                _derived(observed, int(str(rest_value)) if rest_value is not None else None)
            )
        rc.update_row(store, "spectral_features", feature_id, changes)
        store.audit_action(actor, "feature.update", str(feature_id), {"fields": sorted(changes)})
        return enrich_feature(fetch_by_id(store, "spectral_features", feature_id, "feature"))


def delete_feature(store: Store, *, actor: str, feature_id: int) -> Row:
    """Delete a feature recorded in error, audited with its identity."""
    actor = vt.require_actor(actor)
    feature_id = vn.require_id(feature_id, "id")
    with store.transaction():
        row = fetch_by_id(store, "spectral_features", feature_id, "feature")
        store.conn.execute("DELETE FROM spectral_features WHERE id = ?", (feature_id,))
        store.audit_action(
            actor,
            "feature.delete",
            str(feature_id),
            target=row["target_code"],
            product=row["product_code"],
            wavelength_milli_angstrom=row["wavelength_milli_angstrom"],
            element=row["element"],
        )
        return enrich_feature(row)
