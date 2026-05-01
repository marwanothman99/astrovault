"""Astrometric solutions: lifecycle, atomic activation, transforms."""

import pytest

from astrovault import astrometric_solutions as sol
from astrovault import solution_transforms as transforms
from astrovault.errors import ConflictError, NotFoundError, StateError, ValidationError
from astrovault.products import create_product
from astrovault.store import Store
from tests.astrometry_seed import make_solution
from tests.conftest import ACTOR, make_exposure, raises_code


@pytest.fixture()
def astro(astrometry_store: Store) -> Store:
    return astrometry_store


def test_create_draft_enriches_exact_integers(astro: Store) -> None:
    row = make_solution(astro, epoch="2027.5")
    assert row["status"] == "draft"
    assert row["centre_ra_microarcsec"] == 150 * 3_600_000_000
    assert row["centre_ra_sexagesimal"] == "10:00:00.00"
    assert row["centre_dec_sexagesimal"] == "-30:00:00.0"
    assert row["plate_scale_milli_arcsec_per_pixel"] == 250
    assert row["plate_scale_arcsec_per_pixel"] == "0.25"
    assert row["rms_milli_arcsec"] == 50 and row["rms_arcsec"] == "0.05"
    assert row["reference_pixel_x_milli"] == 2_048_500
    assert row["epoch_micro_year"] == 2_027_500_000 and row["epoch"] == "2027.5"
    assert sol.get_solution(astro, "sol-1")["reference_catalogue"] == "Gaia DR3"


def test_create_refusals(astro: Store) -> None:
    make_solution(astro)
    with raises_code(ConflictError, "astrometric_solution_exists"):
        make_solution(astro)
    with raises_code(ValidationError, "invalid_choice"):
        make_solution(astro, "sol-2", status="superseded")
    with raises_code(NotFoundError, "exposure_not_found"):
        make_solution(astro, "sol-3", exposure_id=999)
    with raises_code(NotFoundError, "product_not_found"):
        make_solution(astro, "sol-4", product_code="ghost")
    with raises_code(ValidationError, "out_of_range"):
        make_solution(astro, "sol-5", matched_stars=-1)
    with raises_code(ValidationError, "ambiguous_coordinate"):
        make_solution(astro, "sol-6", centre_ra_sexagesimal="10:00:00.00")


def test_activation_supersedes_incumbent_atomically(run_with_target: Store) -> None:
    astro = run_with_target
    exposure_id = int(make_exposure(astro)["id"])
    first = make_solution(astro, "sol-a", exposure_id=exposure_id, status="active")
    assert first["status"] == "active"
    make_solution(astro, "sol-b", exposure_id=exposure_id)
    activated = sol.activate_solution(astro, actor=ACTOR, code="sol-b")
    assert activated["status"] == "active"
    assert activated["superseded"] == ["sol-a"]
    assert sol.get_solution(astro, "sol-a")["status"] == "superseded"
    assert sol.active_solution(astro, exposure_id=exposure_id)["code"] == "sol-b"
    # Rollback is re-activation of the superseded row.
    rolled = sol.activate_solution(astro, actor=ACTOR, code="sol-a")
    assert rolled["superseded"] == ["sol-b"]
    assert sol.active_solution(astro, exposure_id=exposure_id)["code"] == "sol-a"


def test_create_active_supersedes_and_product_scope(run_with_target: Store) -> None:
    astro = run_with_target
    exposure_id = int(make_exposure(astro)["id"])
    create_product(
        astro,
        actor=ACTOR,
        code="red-1",
        product_type="reduced",
        pipeline_name="reduce",
        pipeline_version="1.0",
        file_path="red-1/1.fits",
        size_bytes=1000,
        checksum_sha256="c" * 64,
        exposure_id=exposure_id,
    )
    make_solution(astro, "sol-p1", product_code="red-1", status="active")
    make_solution(astro, "sol-p2", product_code="red-1", status="active")
    assert sol.get_solution(astro, "sol-p1")["status"] == "superseded"
    assert sol.active_solution(astro, product_code="red-1")["code"] == "sol-p2"
    # Product and exposure citations must agree.
    other = int(make_exposure(astro, started_at="2027-03-01T20:20:00Z")["id"])
    with raises_code(StateError, "exposure_mismatch"):
        make_solution(astro, "sol-x", exposure_id=other, product_code="red-1")
    agreed = make_solution(astro, "sol-y", exposure_id=exposure_id, product_code="red-1")
    assert agreed["exposure_id"] == exposure_id


def test_activation_gates_and_state_errors(astro: Store) -> None:
    make_solution(astro, "sol-thin", matched_stars=2)
    with raises_code(StateError, "too_few_matched_stars"):
        sol.activate_solution(astro, actor=ACTOR, code="sol-thin")
    with raises_code(StateError, "too_few_matched_stars"):
        make_solution(astro, "sol-thin2", matched_stars=1, status="active")
    make_solution(astro, "sol-ok", status="active")
    with raises_code(StateError, "solution_already_active"):
        sol.activate_solution(astro, actor=ACTOR, code="sol-ok")
    retired = sol.supersede_solution(astro, actor=ACTOR, code="sol-ok")
    assert retired["status"] == "superseded"
    with raises_code(StateError, "solution_already_superseded"):
        sol.supersede_solution(astro, actor=ACTOR, code="sol-ok")
    abandoned = sol.supersede_solution(astro, actor=ACTOR, code="sol-thin")
    assert abandoned["status"] == "superseded"


def test_active_solution_scope_errors(run_with_target: Store) -> None:
    astro = run_with_target
    exposure_id = int(make_exposure(astro)["id"])
    with raises_code(StateError, "ambiguous_solution_scope"):
        sol.active_solution(astro)
    with raises_code(StateError, "ambiguous_solution_scope"):
        sol.active_solution(astro, exposure_id=exposure_id, product_code="red-1")
    with raises_code(NotFoundError, "active_solution_not_found"):
        sol.active_solution(astro, exposure_id=exposure_id)
    with raises_code(NotFoundError, "exposure_not_found"):
        sol.active_solution(astro, exposure_id=999)


def test_update_draft_evidence_and_frozen_active(astro: Store) -> None:
    make_solution(astro)
    updated = sol.update_solution(
        astro, actor=ACTOR, code="sol-1", matched_stars=131, rms="0.04", notes="refit"
    )
    assert updated["matched_stars"] == 131 and updated["rms_milli_arcsec"] == 40
    sol.activate_solution(astro, actor=ACTOR, code="sol-1")
    with raises_code(StateError, "solution_frozen"):
        sol.update_solution(astro, actor=ACTOR, code="sol-1", matched_stars=200)
    noted = sol.update_solution(astro, actor=ACTOR, code="sol-1", notes="adopted")
    assert noted["notes"] == "adopted"
    with raises_code(ValidationError, "no_changes"):
        sol.update_solution(astro, actor=ACTOR, code="sol-1")


def test_list_filters_and_search(run_with_target: Store) -> None:
    astro = run_with_target
    exposure_id = int(make_exposure(astro)["id"])
    make_solution(astro, "sol-a", exposure_id=exposure_id, status="active")
    make_solution(astro, "sol-b", reference_catalogue="2MASS")
    rows, total = sol.list_solutions(astro)
    assert total == 2 and [row["code"] for row in rows] == ["sol-a", "sol-b"]
    rows, total = sol.list_solutions(astro, exposure_id=exposure_id)
    assert total == 1 and rows[0]["code"] == "sol-a"
    with raises_code(NotFoundError, "exposure_not_found"):
        sol.list_solutions(astro, exposure_id=999)
    with raises_code(NotFoundError, "product_not_found"):
        sol.list_solutions(astro, product_code="ghost")


def test_transform_reports(astro: Store) -> None:
    make_solution(astro, status="active")
    sky = transforms.pixel_to_sky_report(astro, "sol-1", x="2048.5", y="2048.5")
    assert sky["active"] is True and sky["solution_status"] == "active"
    assert sky["ra_deg"] == "150" and sky["dec_deg"] == "-30"
    assert sky["tangent_xi_arcsec"] == "0.000"
    pixel = transforms.sky_to_pixel_report(astro, "sol-1", ra_deg="150", dec_deg="-30")
    assert pixel["x"] == "2048.5" and pixel["inside_image"] is True
    outside = transforms.sky_to_pixel_report(astro, "sol-1", ra_deg="151", dec_deg="-30")
    assert outside["inside_image"] is False
    footprint = transforms.footprint_report(astro, "sol-1")
    corners = footprint["corners"]
    assert isinstance(corners, list) and len(corners) == 4
    # 4096 px at 0.25 arcsec/px is 1024 arcsec a side: planar
    # area (1024/3600)^2 sq deg = 80909 micro-sq-deg, by hand.
    assert footprint["planar_area_micro_sq_deg"] == 80_909
    with raises_code(NotFoundError, "astrometric_solution_not_found"):
        transforms.footprint_report(astro, "ghost")
