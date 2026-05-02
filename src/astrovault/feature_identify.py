"""Feature identification: ranked catalogue candidates for a wavelength.

Identification matches an observed wavelength against the
catalogue -- seeded/custom lamp lines plus the declared
astrophysical rest lines -- within a stated tolerance,
optionally at an assumed redshift (expected observed wavelength
is ``rest * (1 + z)`` in exact arithmetic). Candidates rank by
absolute delta, then catalogue intensity, then species text:
proximity is evidence, brightness is a prior, and the final
alphabetical key is arbitrary but stable, so the same query
against the same database returns the same order on every run.
The full ranked list is the honest answer when two species sit
inside the tolerance; truncation is flagged and makes the
answer partial, because a candidate list cut at twenty in a
crowded region is a suggestion, not a census.

Tolerance is inclusive and exact. A candidate whose delta
equals the tolerance to the milli-angstrom is inside, and the
comparison is made on fractions before rounding, so a delta of
2000.4 milli-angstrom against a 2000 tolerance is outside even
though it would display as 2000. Each candidate carries the
redshift it would imply on its own -- the cross-check that
lets an operator see a top candidate implying z = 0.104 for a
galaxy known at 0.100, ranked first but visibly discrepant.
Split from ``feature_analysis`` at the identification seam.
"""

from __future__ import annotations

from fractions import Fraction

from astrovault import validation_numbers as vn
from astrovault import vocab_spectroscopy as vs
from astrovault.errors import refuse
from astrovault.lamp_reference import ASTRO_REFERENCE_LINES
from astrovault.spectral_features import get_feature, redshift_micro
from astrovault.spectroscopy_common import parse_wavelength
from astrovault.store import Store
from astrovault.validation_text import optional_choice


def identify_feature(
    store: Store,
    *,
    feature_id: int | None = None,
    wavelength_angstrom: str | int | None = None,
    wavelength_milli_angstrom: int | None = None,
    tolerance_milli_angstrom: int = vs.DEFAULT_IDENTIFY_TOLERANCE_MILLI_ANGSTROM,
    lamp_type: str | None = None,
    assumed_redshift_micro: int = 0,
    limit: int = vs.DEFAULT_IDENTIFY_LIMIT,
) -> dict[str, object]:
    """Ranked catalogue candidates for an observed wavelength.

    Give a stored feature or a wavelength, not both. A lamp-type
    filter restricts the catalogue to that lamp's lines (the
    arc-identification case); without it, astrophysical rest
    lines compete beside lamp lines.
    """
    tolerance = vn.require_int(
        tolerance_milli_angstrom,
        "tolerance_milli_angstrom",
        minimum=0,
        maximum=vs.MAX_IDENTIFY_TOLERANCE_MILLI_ANGSTROM,
    )
    limit = vn.require_int(limit, "limit", minimum=1, maximum=vs.MAX_IDENTIFY_LIMIT)
    assumed = vn.require_int(
        assumed_redshift_micro,
        "assumed_redshift_micro",
        minimum=vs.MIN_REDSHIFT_MICRO,
        maximum=vs.MAX_REDSHIFT_MICRO,
    )
    lamp_type = optional_choice(lamp_type, vs.LAMP_TYPES, "lamp_type")
    if feature_id is not None and (
        wavelength_angstrom is not None or wavelength_milli_angstrom is not None
    ):
        raise refuse(
            "ambiguous_quantity",
            "give a feature or a wavelength, not both",
        )
    if feature_id is not None:
        observed = int(get_feature(store, feature_id)["wavelength_milli_angstrom"])
    else:
        observed = parse_wavelength(wavelength_angstrom, wavelength_milli_angstrom)
    catalogue: list[dict[str, object]] = []
    rows = store.query(
        "SELECT id, lamp_type, wavelength_milli_angstrom, relative_intensity, species, source "
        "FROM lamp_lines WHERE (? IS NULL OR lamp_type = ?) "
        "ORDER BY wavelength_milli_angstrom, id",
        (lamp_type, lamp_type),
    )
    for row in rows:
        catalogue.append(
            {
                "species": row["species"],
                "catalogue_wavelength_milli_angstrom": int(row["wavelength_milli_angstrom"]),
                "relative_intensity": int(row["relative_intensity"]),
                "source": f"lamp-line:{row['source']}",
                "lamp_type": row["lamp_type"],
                "kind": None,
                "lamp_line_id": int(row["id"]),
            }
        )
    if lamp_type is None:
        for species, wavelength, intensity, kind in ASTRO_REFERENCE_LINES:
            catalogue.append(
                {
                    "species": species,
                    "catalogue_wavelength_milli_angstrom": wavelength,
                    "relative_intensity": intensity,
                    "source": "astro-reference",
                    "lamp_type": None,
                    "kind": kind,
                    "lamp_line_id": None,
                }
            )
    factor = Fraction(1_000_000 + assumed, 1_000_000)
    candidates: list[tuple[Fraction, int, str, dict[str, object]]] = []
    for entry in catalogue:
        rest = int(str(entry["catalogue_wavelength_milli_angstrom"]))
        expected = rest * factor
        delta = Fraction(observed) - expected
        if abs(delta) <= tolerance:
            rounded_delta = vn.round_half_even_fraction(delta)
            candidates.append(
                (
                    abs(delta),
                    -int(str(entry["relative_intensity"])),
                    str(entry["species"]),
                    {
                        **entry,
                        "catalogue_wavelength_angstrom": vn.format_milli(rest),
                        "expected_observed_milli_angstrom": vn.round_half_even_fraction(expected),
                        "delta_milli_angstrom": rounded_delta,
                        "delta_angstrom": vn.format_milli(rounded_delta),
                        "implied_redshift_micro": redshift_micro(observed, rest),
                    },
                )
            )
    candidates.sort(key=lambda item: (item[0], item[1], item[2]))
    ranked = [entry for _abs, _neg, _species, entry in candidates[:limit]]
    return {
        "feature_id": feature_id,
        "observed_wavelength_milli_angstrom": observed,
        "observed_wavelength_angstrom": vn.format_milli(observed),
        "tolerance_milli_angstrom": tolerance,
        "assumed_redshift_micro": assumed,
        "lamp_type": lamp_type,
        "candidate_count": len(candidates),
        "candidates": ranked,
        "truncated": len(candidates) > limit,
    }
