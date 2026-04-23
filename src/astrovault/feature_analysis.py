"""Feature analysis: redshift grouping and Doppler RV.

Identification lives in ``feature_identify``, split at that seam
when this module outgrew the size ceiling; what remains is the
group redshift estimate and the Doppler bridge.

Redshift grouping takes features with rest wavelengths and
estimates z as the exact median of the per-feature ratios —
median, not mean, so one misidentified line cannot drag the
estimate — flagging outliers beyond a stated tolerance in
micro-units. The report is a partial answer (exit 1) while any
outlier stands or the feature cap truncates the group.

Doppler velocity is the non-relativistic ``c * delta / rest``
with the exact SI speed of light, stated in the payload; there
is no cross-correlation because Astrovault stores line lists, not
spectrum arrays, and a correlation over invented pixels would
be decoration. ``record_feature_rv`` bridges to the radial-
velocity series: the feature's derived velocity becomes an RV
observation under the same spectrograph/provenance rules as
``rv record``.

The group redshift is a median of ratios for robustness: one
misidentified line among nine should flag itself as an
outlier, not drag the estimate.  The median is exact, the
deviation is measured in micro-units against a stated
tolerance, and outliers make the answer partial rather than
wrong-quiet.  An operator who trusts the outlier can widen
the tolerance explicitly and watch the flag clear.

Doppler velocity is labelled non-relativistic wherever it
appears.  At redshift a hundredth the correction is already
measurable, and a payload that printed only the number would
invite its use where the formula has stopped meaning what
the reader thinks it means.  Recording into the radial
velocity series reuses that domain's own bounds, so a
galaxy-scale shift is refused there instead of polluting a
stellar velocity curve.

Group estimates cap at five hundred features and say so.
A target with more measured features than that is a survey
catalogue, and its redshift belongs to the survey pipeline;
the cap keeps one command from turning into a batch job
while still answering for the overwhelming majority of
objects.  Explicit identifier lists over the cap are refused
instead of truncated, because a caller who named six hundred
features meant all six hundred.

The radial-velocity bridge takes the velocity from the
stored derivation, never from a restated figure.  A caller
who could type the velocity could also typo it, and the
resulting series point would disagree with the feature it
claims to come from.  Instrument and instant may be
overridden because provenance gaps are real; the number
itself may not.

What this module will not do
----------------------------
It will not cross-correlate.  Cross-correlation needs a
spectrum array and a template, and Astrovault stores neither;
a correlation computed over line lists would be a
similarity score wearing a physical name.  The honest
tools for line lists are the ones provided: ranked
candidates by delta, a median-ratio group redshift with
outliers named, and a Doppler velocity with its formula
and its limits printed beside it.  An operator who needs
template matching has a pipeline for that, and its results
enter here as measured features with provenance.

It will not silently widen tolerances.  Every search
states its tolerance, defaults are documented, and a
result at the boundary is decided exactly.  A tool that
helpfully expanded its own search when nothing matched
would return candidates the operator never asked about,
ranked as if they had.

"""

from __future__ import annotations

from collections.abc import Sequence
from fractions import Fraction

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_spectroscopy as vs
from astrovault.errors import refuse, state
from astrovault.facility_common import optional_at
from astrovault.rv_observations import record_rv_observation
from astrovault.spectral_features import doppler_milli_m_s, get_feature, redshift_micro
from astrovault.spectroscopy_common import (
    fetch_optional_parent,
    optional_wavelength,
)
from astrovault.store import Row, Store


def _group_features(
    store: Store,
    feature_ids: Sequence[int] | None,
    target_code: str | None,
    product_code: str | None,
) -> tuple[list[Row], bool]:
    """Features with rest wavelengths for a redshift group, capped."""
    if feature_ids is not None:
        if not feature_ids:
            raise refuse("no_features", "state at least one feature for a redshift group")
        if len(feature_ids) > vs.MAX_REDSHIFT_FEATURES:
            raise refuse(
                "too_many_features",
                f"a redshift group takes at most {vs.MAX_REDSHIFT_FEATURES} features",
            )
        rows = [get_feature(store, feature_id) for feature_id in feature_ids]
        for row in rows:
            if row["rest_wavelength_milli_angstrom"] is None:
                raise state(
                    "feature_without_rest_wavelength",
                    f"feature {row['id']} has no rest wavelength; "
                    "it cannot join a redshift group",
                )
        return rows, False
    target_code = fetch_optional_parent(store, target_code, "target_code", "targets", "target")
    product_code = fetch_optional_parent(
        store, product_code, "product_code", "data_products", "product"
    )
    if target_code is None and product_code is None:
        raise refuse(
            "provenance_required",
            "state feature ids, a target, or a product for a redshift group",
        )
    rows = store.query(
        "SELECT * FROM spectral_features "
        "WHERE rest_wavelength_milli_angstrom IS NOT NULL "
        "AND (? IS NULL OR target_code = ?) AND (? IS NULL OR product_code = ?) "
        "ORDER BY wavelength_milli_angstrom, id LIMIT ?",
        (target_code, target_code, product_code, product_code, vs.MAX_REDSHIFT_FEATURES + 1),
    )
    truncated = len(rows) > vs.MAX_REDSHIFT_FEATURES
    return rows[: vs.MAX_REDSHIFT_FEATURES], truncated


def redshift_estimate(
    store: Store,
    *,
    feature_ids: Sequence[int] | None = None,
    target_code: str | None = None,
    product_code: str | None = None,
    tolerance_micro: int = vs.DEFAULT_REDSHIFT_TOLERANCE_MICRO,
) -> dict[str, object]:
    """Median redshift of a feature group with outliers flagged.

    ``ok`` is false (partial answer, exit 1) while any feature
    deviates from the median by more than the tolerance, or the
    group was truncated at the declared cap.
    """
    tolerance = vn.require_int(
        tolerance_micro,
        "tolerance_micro",
        minimum=0,
        maximum=vs.MAX_REDSHIFT_TOLERANCE_MICRO,
    )
    rows, truncated = _group_features(store, feature_ids, target_code, product_code)
    if not rows:
        raise state(
            "no_features_with_rest_wavelength",
            "no features with rest wavelengths in the stated group",
        )
    ratios = [
        Fraction(
            int(row["wavelength_milli_angstrom"]) - int(row["rest_wavelength_milli_angstrom"]),
            int(row["rest_wavelength_milli_angstrom"]),
        )
        for row in rows
    ]
    ordered = sorted(ratios)
    middle = len(ordered) // 2
    median = ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2
    features: list[dict[str, object]] = []
    outliers = 0
    for row, ratio in zip(rows, ratios, strict=True):
        deviation = ratio - median
        is_outlier = abs(deviation) * 1_000_000 > tolerance
        outliers += 1 if is_outlier else 0
        features.append(
            {
                "feature_id": int(row["id"]),
                "element": row["element"],
                "kind": row["kind"],
                "wavelength_milli_angstrom": int(row["wavelength_milli_angstrom"]),
                "rest_wavelength_milli_angstrom": int(row["rest_wavelength_milli_angstrom"]),
                "redshift_micro": vn.round_half_even_fraction(ratio * 1_000_000),
                "deviation_micro": vn.round_half_even_fraction(deviation * 1_000_000),
                "outlier": is_outlier,
            }
        )
    estimate = vn.round_half_even_fraction(median * 1_000_000)
    return {
        "target_code": target_code,
        "product_code": product_code,
        "feature_count": len(rows),
        "redshift_micro": estimate,
        "redshift": vn.format_micro(estimate),
        "tolerance_micro": tolerance,
        "outlier_count": outliers,
        "truncated": truncated,
        "features": features,
        "ok": outliers == 0 and not truncated,
    }


def doppler_feature(
    store: Store,
    feature_id: int,
    *,
    rest_wavelength_angstrom: str | int | None = None,
    rest_wavelength_milli_angstrom: int | None = None,
) -> dict[str, object]:
    """Doppler velocity of one feature against its rest wavelength.

    A rest wavelength may be stated for an unidentified feature
    without recording the identification; the formula and its
    non-relativistic limit are stated in the payload.
    """
    feature = get_feature(store, feature_id)
    rest = optional_wavelength(
        rest_wavelength_angstrom, rest_wavelength_milli_angstrom, "rest_wavelength_angstrom"
    )
    if rest is None:
        stored = feature["rest_wavelength_milli_angstrom"]
        rest = int(stored) if stored is not None else None
    if rest is None:
        raise state(
            "rest_wavelength_required",
            f"feature {feature_id} has no rest wavelength; state one to derive a velocity",
        )
    observed = int(feature["wavelength_milli_angstrom"])
    velocity = doppler_milli_m_s(observed, rest)
    redshift = redshift_micro(observed, rest)
    return {
        "feature_id": feature_id,
        "element": feature["element"],
        "kind": feature["kind"],
        "observed_wavelength_milli_angstrom": observed,
        "rest_wavelength_milli_angstrom": rest,
        "delta_milli_angstrom": observed - rest,
        "redshift_micro": redshift,
        "redshift": vn.format_micro(redshift),
        "velocity_milli_m_s": velocity,
        "velocity_m_s": vn.format_milli(velocity),
        "formula": "v = c * (observed - rest) / rest (non-relativistic)",
        "relativistic_correction_significant": abs(redshift) > 10_000,
    }


def record_feature_rv(
    store: Store,
    *,
    actor: str,
    feature_id: int,
    uncertainty_m_s: str | int | None = None,
    uncertainty_milli_m_s: int | None = None,
    observed_at: str | None = None,
    instrument_code: str | None = None,
    candidate_code: str | None = None,
    exposure_id: int | None = None,
    notes: str = "",
) -> dict[str, object]:
    """Record a feature's Doppler velocity into the RV series, audited.

    Target, instrument, and instant come from the feature unless
    overridden; all three must resolve, because an RV observation
    without them cannot join a periodogram. The velocity itself
    is the feature's stored derivation, never restated by hand.
    """
    actor = vt.require_actor(actor)
    feature = get_feature(store, feature_id)
    if feature["rest_wavelength_milli_angstrom"] is None:
        raise state(
            "rest_wavelength_required",
            f"feature {feature_id} has no rest wavelength; identify it before recording an RV",
        )
    target_code = feature["target_code"]
    if target_code is None:
        raise state(
            "feature_without_target",
            f"feature {feature_id} names no target; its velocity cannot join an RV series",
        )
    instrument = vt.optional_code(instrument_code, "instrument_code") or feature["instrument_code"]
    if instrument is None:
        raise state(
            "instrument_required",
            f"feature {feature_id} names no instrument; state one to record an RV",
        )
    instant = optional_at(observed_at, "observed_at") or feature["observed_at"]
    if instant is None:
        raise state(
            "observed_at_required",
            f"feature {feature_id} has no observed instant; state one to record an RV",
        )
    with store.transaction():
        observation = record_rv_observation(
            store,
            actor=actor,
            target_code=str(target_code),
            observed_at=str(instant),
            velocity_milli_m_s=int(feature["velocity_milli_m_s"]),
            uncertainty_m_s=uncertainty_m_s,
            uncertainty_milli_m_s=uncertainty_milli_m_s,
            instrument_code=str(instrument),
            candidate_code=candidate_code,
            exposure_id=exposure_id,
            notes=notes or f"from spectral feature {feature_id}",
        )
        store.audit_action(
            actor,
            "feature.record-rv",
            str(feature_id),
            rv_observation_id=observation["id"],
            velocity_milli_m_s=feature["velocity_milli_m_s"],
        )
    return {
        "feature_id": feature_id,
        "velocity_milli_m_s": int(feature["velocity_milli_m_s"]),
        "velocity_m_s": feature["velocity_m_s"],
        "rv_observation": observation,
    }
