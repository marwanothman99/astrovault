"""Cross-matching: ambiguity, wrap/pole separations, catalogues."""

import pytest

from astrovault import crossmatch as xm
from astrovault.coordinates import MICROARCSEC_PER_DEGREE as UAS
from astrovault.errors import NotFoundError, StateError, ValidationError
from astrovault.store import Store
from tests.conftest import raises_code


def entry(code: str, ra_deg: float, dec_deg: float) -> xm.CatalogueEntry:
    return xm.CatalogueEntry(code, round(ra_deg * UAS), round(dec_deg * UAS))


@pytest.fixture()
def astro(astrometry_store: Store) -> Store:
    return astrometry_store


def test_ambiguous_multiple_matches_reported() -> None:
    left = [entry("a", 150.0, -30.0)]
    right = [entry("b", 150.001, -30.0), entry("c", 149.9995, -30.0), entry("d", 151.0, -30.0)]
    report = xm.cross_match(left, right, 10_000)  # 10 arcsec radius
    assert report["ok"] is False
    ambiguous = report["ambiguous"]
    assert isinstance(ambiguous, list) and len(ambiguous) == 1
    candidates = ambiguous[0]["candidates"]
    assert [candidate["right"] for candidate in candidates] == ["c", "b"]  # nearest first
    matches = report["matches"]
    assert isinstance(matches, list)
    assert [match["nearest"] for match in matches] == [True, False]
    assert report["unmatched_left"] == []
    assert report["unmatched_right"] == ["d"]


def test_unmatched_both_sides_and_clean_match() -> None:
    left = [entry("a", 150.0, -30.0), entry("lonely", 10.0, 10.0)]
    right = [entry("b", 150.0001, -30.0), entry("far", 200.0, 40.0)]
    report = xm.cross_match(left, right, 5_000)
    assert report["ok"] is True
    assert report["unmatched_left"] == ["lonely"]
    assert report["unmatched_right"] == ["far"]
    matches = report["matches"]
    assert isinstance(matches, list) and len(matches) == 1
    # 0.0001 deg RA at dec -30 is 0.36*cos(30) = 0.312 arcsec.
    assert abs(int(matches[0]["separation_microarcsec"]) - 311_769) < 100


def test_ra_wrap_and_pole_separations() -> None:
    west, east = entry("west", 359.99, 0.0), entry("east", 0.01, 0.0)
    # Across 0h the arc is 0.02 deg = 72 arcsec, not 359.98 deg.
    assert abs(xm.separation_microarcsec(west, east) - 72_000_000) < 1000
    report = xm.cross_match([west], [east], 100_000)
    assert report["ok"] is True and report["unmatched_left"] == []
    pole_a, pole_b = entry("pa", 0.0, 89.99), entry("pb", 180.0, 89.99)
    # Opposite sides of the pole: 0.02 deg of arc over the top.
    assert abs(xm.separation_microarcsec(pole_a, pole_b) - 72_000_000) < 100_000


def test_duplicate_and_cap_refusals() -> None:
    with raises_code(ValidationError, "duplicate_target"):
        xm.cross_match([entry("a", 1, 1), entry("a", 2, 2)], [], 1000)
    many = [entry(f"t-{index}", 1.0, 1.0) for index in range(5001)]
    with raises_code(StateError, "too_many_targets"):
        xm.cross_match(many, [], 1000)


def test_catalogue_sources_and_nearest(astro: Store) -> None:
    # field-a: pm-1 (150,-30), ref-1 (150.01,-29.99): separation
    # sqrt((36cos30)^2 + 36^2) = 47.6 arcsec by hand.
    report = xm.crossmatch_targets(
        astro, left_catalogue="field-a", right_catalogue="field-a", radius="60"
    )
    matches = report["matches"]
    assert isinstance(matches, list) and len(matches) == 2
    assert abs(int(matches[0]["separation_microarcsec"]) - 47_600_000) < 200_000
    assert report["left_source"] == "field-a"
    nearest = xm.nearest_neighbour(astro, "pm-1", right_catalogue="field-a", radius="60")
    assert nearest["ok"] is True
    found = nearest["nearest"]
    assert isinstance(found, dict) and found["right"] == "ref-1"
    tight = xm.nearest_neighbour(astro, "pm-1", right_catalogue="field-a", radius="10")
    assert tight["ok"] is False
    assert tight["candidates_within_radius"] == 0
    explicit = xm.crossmatch_targets(
        astro, left_targets="wrap-1", right_targets="wrap-2,pm-1", radius="100"
    )
    assert explicit["unmatched_right"] == ["pm-1"]
    with raises_code(NotFoundError, "catalogue_not_found"):
        xm.crossmatch_targets(astro, left_catalogue="ghost", right_catalogue="field-a", radius="1")
    with raises_code(ValidationError, "ambiguous_catalogue_source"):
        xm.crossmatch_targets(
            astro,
            left_targets="pm-1",
            left_catalogue="field-a",
            right_catalogue="field-a",
            radius="1",
        )
    with raises_code(NotFoundError, "target_not_found"):
        xm.crossmatch_targets(astro, left_targets="ghost", right_catalogue="field-a", radius="1")
