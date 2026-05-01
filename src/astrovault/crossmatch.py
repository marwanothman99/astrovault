"""Positional cross-matching between target lists and catalogues.

Matching is by great-circle separation on the sphere -- the
stable ``atan2`` form the astronomy module already uses -- so
pairs straddling RA 0h and pairs near a pole match by their
true arc, not by a coordinate difference that explodes or
wraps. Positions are integer micro-arcseconds (a target's
nominal catalogue position, converted exactly as offsets are),
separations are reported in micro-arcseconds rounded half-even
from the spherical computation, and the radius is stated in
milli-arcseconds. Deterministic ordering -- separation, then
code -- means the same inputs always produce the same report,
byte for byte.

Ambiguity is a first-class answer, not a tie broken quietly.
When two right-hand entries fall inside one left entry's
radius, both are listed as candidates, the nearest is marked,
the left entry appears in the ambiguous list, and the report's
``ok`` goes false so the CLI exits 1 while ambiguity stands:
choosing between two plausible counterparts is a science
decision, and the tool's job is to surface it with separations
attached. Unmatched entries on both sides are listed plainly;
an unmatched left entry is information, not failure, and does
not by itself fail the report.

Sources are explicit target-code lists or a catalogue name
(the ``catalogue`` text targets already carry). A catalogue
source reads active targets only -- retired entries are not
counterparts -- while an explicitly named target is matched as
named, retired or not, because the operator said its name.
Either side is capped at the declared bound and refused beyond
it with the count shown; the matcher is quadratic by design at
catalogue sizes a CLI should judge in one command, and a
spatial index for million-row catalogues is a different tool.
"""

from __future__ import annotations

from dataclasses import dataclass

from astrovault import astrometry_common as ac
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_astrometry as va
from astrovault.astro import angular_separation_degrees
from astrovault.coordinates import MICROARCSEC_PER_DEGREE
from astrovault.errors import missing, refuse, state
from astrovault.store import Store


@dataclass(frozen=True)
class CatalogueEntry:
    """One matchable position: a code and integer micro-arcseconds."""

    code: str
    ra_microarcsec: int
    dec_microarcsec: int


def separation_microarcsec(left: CatalogueEntry, right: CatalogueEntry) -> int:
    """Great-circle separation in micro-arcseconds, RA-wrap safe."""
    degrees = angular_separation_degrees(
        left.ra_microarcsec / MICROARCSEC_PER_DEGREE,
        left.dec_microarcsec / MICROARCSEC_PER_DEGREE,
        right.ra_microarcsec / MICROARCSEC_PER_DEGREE,
        right.dec_microarcsec / MICROARCSEC_PER_DEGREE,
    )
    return ac.round_half_even_float(degrees * MICROARCSEC_PER_DEGREE)


def _candidates(
    entry: CatalogueEntry, others: list[CatalogueEntry], radius_microarcsec: int
) -> list[tuple[int, CatalogueEntry]]:
    found = [
        (separation_microarcsec(entry, other), other)
        for other in others
        if other.code != entry.code
    ]
    within = [pair for pair in found if pair[0] <= radius_microarcsec]
    return sorted(within, key=lambda pair: (pair[0], pair[1].code))


def cross_match(
    left: list[CatalogueEntry], right: list[CatalogueEntry], radius_milli_arcsec: int
) -> dict[str, object]:
    """Match two entry lists within a radius; ambiguity reported."""
    for side, entries in (("left", left), ("right", right)):
        if len(entries) > va.MAX_CROSSMATCH_TARGETS:
            raise state(
                "too_many_targets",
                f"cross-match judges at most {va.MAX_CROSSMATCH_TARGETS} {side} "
                f"targets; got {len(entries)}",
            )
        codes = [entry.code for entry in entries]
        if len(set(codes)) != len(codes):
            raise refuse("duplicate_target", f"duplicate target code in {side} list")
    radius_microarcsec = radius_milli_arcsec * 1000
    matches: list[dict[str, object]] = []
    ambiguous: list[dict[str, object]] = []
    unmatched_left: list[str] = []
    matched_right: set[str] = set()
    for entry in left:
        candidates = _candidates(entry, right, radius_microarcsec)
        if not candidates:
            unmatched_left.append(entry.code)
            continue
        for rank, (separation, other) in enumerate(candidates):
            matched_right.add(other.code)
            matches.append(
                {
                    "left": entry.code,
                    "right": other.code,
                    "separation_microarcsec": separation,
                    "separation_arcsec": vn.format_micro(separation),
                    "nearest": rank == 0,
                    "candidate_count": len(candidates),
                }
            )
        if len(candidates) > 1:
            ambiguous.append(
                {
                    "left": entry.code,
                    "candidates": [
                        {
                            "right": other.code,
                            "separation_microarcsec": separation,
                            "separation_arcsec": vn.format_micro(separation),
                        }
                        for separation, other in candidates
                    ],
                }
            )
    return {
        "radius_milli_arcsec": radius_milli_arcsec,
        "radius_arcsec": vn.format_milli(radius_milli_arcsec),
        "left_count": len(left),
        "right_count": len(right),
        "matches": matches,
        "ambiguous": ambiguous,
        "unmatched_left": unmatched_left,
        "unmatched_right": [entry.code for entry in right if entry.code not in matched_right],
        "ok": not ambiguous,
        "model": "great-circle separation; nearest marked; "
        "ambiguity is reported, never tie-broken silently",
    }


def _parse_codes(codes: str | list[str] | None, field: str) -> list[str] | None:
    if codes is None:
        return None
    names = codes.split(",") if isinstance(codes, str) else list(codes)
    parsed = [vt.require_code(name.strip(), field) for name in names if name.strip()]
    if not parsed:
        raise refuse("blank_field", f"{field} names no targets")
    return parsed


def _load_side(
    store: Store,
    codes: str | list[str] | None,
    catalogue: str | None,
    side: str,
) -> list[CatalogueEntry]:
    parsed = _parse_codes(codes, f"{side}_targets")
    if (parsed is None) == (catalogue is None):
        raise refuse(
            "ambiguous_catalogue_source",
            f"give exactly one of {side} target codes or a {side} catalogue",
        )
    if parsed is not None:
        rows = [store.fetch("targets", code, "target") for code in parsed]
    else:
        name = vt.require_text(catalogue, f"{side}_catalogue", max_length=200)
        rows = store.query(
            "SELECT * FROM targets WHERE catalogue = ? AND status = 'active' ORDER BY code",
            (name,),
        )
        if not rows:
            raise missing("catalogue_not_found", f"no active targets in catalogue {name!r}")
    entries = []
    for row in rows:
        ra, dec = ac.nominal_microarcsec(row)
        entries.append(CatalogueEntry(str(row["code"]), ra, dec))
    return entries


def crossmatch_targets(
    store: Store,
    *,
    left_targets: str | list[str] | None = None,
    left_catalogue: str | None = None,
    right_targets: str | list[str] | None = None,
    right_catalogue: str | None = None,
    radius: str | int | None = None,
    radius_milli_arcsec: int | None = None,
) -> dict[str, object]:
    """Cross-match two target lists/catalogues within a radius."""
    radius_value = ac.parse_radius_mas(radius, radius_milli_arcsec)
    left = _load_side(store, left_targets, left_catalogue, "left")
    right = _load_side(store, right_targets, right_catalogue, "right")
    report = cross_match(left, right, radius_value)
    report["left_source"] = left_catalogue or "explicit list"
    report["right_source"] = right_catalogue or "explicit list"
    return report


def nearest_neighbour(
    store: Store,
    target_code: str,
    *,
    right_targets: str | list[str] | None = None,
    right_catalogue: str | None = None,
    radius: str | int | None = None,
    radius_milli_arcsec: int | None = None,
) -> dict[str, object]:
    """Nearest counterpart of one target; ``ok`` false outside radius."""
    target_code = vt.require_code(target_code, "target_code")
    target = store.fetch("targets", target_code, "target")
    radius_value = ac.parse_radius_mas(radius, radius_milli_arcsec)
    right = _load_side(store, right_targets, right_catalogue, "right")
    ra, dec = ac.nominal_microarcsec(target)
    entry = CatalogueEntry(target_code, ra, dec)
    ranked = sorted(
        (
            (separation_microarcsec(entry, other), other)
            for other in right
            if other.code != target_code
        ),
        key=lambda pair: (pair[0], pair[1].code),
    )
    within = [pair for pair in ranked if pair[0] <= radius_value * 1000]
    nearest = ranked[0] if ranked else None
    return {
        "target": target_code,
        "radius_milli_arcsec": radius_value,
        "radius_arcsec": vn.format_milli(radius_value),
        "candidates_within_radius": len(within),
        "ambiguous": len(within) > 1,
        "nearest": (
            {
                "right": nearest[1].code,
                "separation_microarcsec": nearest[0],
                "separation_arcsec": vn.format_micro(nearest[0]),
                "within_radius": nearest[0] <= radius_value * 1000,
            }
            if nearest is not None
            else None
        ),
        "ok": bool(within),
    }
