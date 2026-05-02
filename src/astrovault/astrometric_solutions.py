"""Astrometric solutions: the WCS-like transform an exposure is read through.

One solution states, in exact integers, everything the gnomonic
transform in ``wcs`` needs -- field centre, reference pixel,
plate scale, rotation, image size -- plus the evidence it was
fitted from: reference catalogue, matched-star count, and RMS.
It may cite an exposure, a data product, both (which must then
agree), or neither, for a standalone reference frame an operator
keeps beside the data it will one day calibrate.

Lifecycle is the point. A solution is drafted, inspected
against its residuals, and activated; activation supersedes the
incumbent for the same exposure or product inside the same
transaction, so there is never a moment with two active
transforms and never a moment with none that a reader could
observe. The partial unique indexes are the schema's backstop
for the same promise. Superseded solutions are history:
positions measured through them cite them and stay reproducible,
and rollback is re-activation, audited like any other act.
Activation refuses fewer than three matched stars -- centre,
scale, and rotation cannot be defined, let alone judged, from
two -- however flattering the claimed RMS.

A draft may be corrected (catalogue spelling, matched count,
RMS, notes) while its operator is still arguing with the fit.
Once active or superseded, only notes may change: the transform
numbers other measurements cite are frozen, and a better fit is
a new solution, not an edit. That freeze is what makes a cited
solution code a complete provenance statement.

Transform reports live in ``solution_transforms``; this module
owns the registry and lifecycle.
"""

from __future__ import annotations

from astrovault import astrometry_common as ac
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_astrometry as va
from astrovault.errors import missing, state
from astrovault.registry_list import Page
from astrovault.registry_shapes import inserter, read_shapes
from astrovault.registry_write import (
    add_notes_change,
    apply_update,
    coded_values,
    fetch_by_id,
    require_changes,
    update_row,
)
from astrovault.store import Row, Store


def enrich_solution(row: Row) -> Row:
    """Decimal spellings beside the stored exact integers."""
    ac.enrich_sky(row, prefix="centre_")
    row["plate_scale_arcsec_per_pixel"] = vn.format_milli(
        int(row["plate_scale_milli_arcsec_per_pixel"])
    )
    row["rotation_deg"] = vn.format_milli(int(row["rotation_milli_deg"]))
    row["rms_arcsec"] = vn.format_milli(int(row["rms_milli_arcsec"]))
    row["reference_pixel_x"] = vn.format_milli(int(row["reference_pixel_x_milli"]))
    row["reference_pixel_y"] = vn.format_milli(int(row["reference_pixel_y_milli"]))
    epoch = row.get("epoch_micro_year")
    row["epoch"] = vn.format_micro(int(epoch)) if epoch is not None else None
    return row


_insert = inserter("astrometric_solutions", "astrometric_solution", enrich=enrich_solution)
_get, _list = read_shapes(
    "astrometric_solutions",
    "astrometric_solution",
    va.SOLUTION_STATUSES,
    ("code", "reference_catalogue", "notes"),
    enrich=enrich_solution,
    filters=(("exposure_id", "int"), ("product_code", None)),
    parent=("product_code", "data_products", "product"),
)


def _check_provenance(store: Store, exposure_id: int | None, product_code: str | None) -> None:
    """Cited exposure/product must exist and agree with each other."""
    if exposure_id is not None:
        fetch_by_id(store, "exposures", exposure_id, "exposure")
    if product_code is not None:
        product = store.fetch("data_products", product_code, "product")
        cited = product["exposure_id"]
        if exposure_id is not None and cited is not None and int(cited) != exposure_id:
            raise state(
                "exposure_mismatch",
                f"product {product_code} was made from exposure {cited}, not {exposure_id}",
            )


def _require_matched(matched_stars: int) -> None:
    if matched_stars < va.MIN_MATCHED_STARS_ACTIVE:
        raise state(
            "too_few_matched_stars",
            f"activation needs at least {va.MIN_MATCHED_STARS_ACTIVE} matched stars; "
            f"this solution has {matched_stars}",
        )


def _supersede_incumbents(store: Store, actor: str, row: Row) -> list[str]:
    """Supersede active solutions sharing this row's exposure/product."""
    incumbents = store.query(
        "SELECT code FROM astrometric_solutions WHERE status = 'active' AND code != ? "
        "AND ((? IS NOT NULL AND exposure_id = ?) OR (? IS NOT NULL AND product_code = ?)) "
        "ORDER BY code",
        (
            row["code"],
            row["exposure_id"],
            row["exposure_id"],
            row["product_code"],
            row["product_code"],
        ),
    )
    superseded = []
    for incumbent in incumbents:
        code = str(incumbent["code"])
        update_row(store, "astrometric_solutions", code, status="superseded")
        store.audit_action(actor, "astrometric_solution.supersede", code, replaced_by=row["code"])
        superseded.append(code)
    return superseded


def create_solution(
    store: Store,
    *,
    actor: str,
    code: str,
    reference_catalogue: str,
    centre_ra_deg: str | int | None = None,
    centre_dec_deg: str | int | None = None,
    centre_ra_sexagesimal: str | None = None,
    centre_dec_sexagesimal: str | None = None,
    centre_ra_microarcsec: int | None = None,
    centre_dec_microarcsec: int | None = None,
    reference_pixel_x: str | int | None = None,
    reference_pixel_x_milli: int | None = None,
    reference_pixel_y: str | int | None = None,
    reference_pixel_y_milli: int | None = None,
    plate_scale: str | int | None = None,
    plate_scale_milli_arcsec_per_pixel: int | None = None,
    rotation: str | int | None = None,
    rotation_milli_deg: int | None = None,
    rms: str | int | None = None,
    rms_milli_arcsec: int | None = None,
    matched_stars: int,
    image_width_pixels: int,
    image_height_pixels: int,
    exposure_id: int | None = None,
    product_code: str | None = None,
    epoch: str | int | None = None,
    epoch_micro_year: int | None = None,
    status: str = "draft",
    notes: str = "",
) -> Row:
    """Record one astrometric solution, audited; active supersedes."""
    actor, code = vt.require_actor_code(actor, code)
    status = vt.require_choice(status, ("draft", "active"), "status")
    matched = vn.require_int(
        matched_stars, "matched_stars", minimum=0, maximum=va.MAX_MATCHED_STARS
    )
    centre_ra, centre_dec = ac.resolve_spellings(
        {
            "ra_deg": centre_ra_deg,
            "dec_deg": centre_dec_deg,
            "ra_sexagesimal": centre_ra_sexagesimal,
            "dec_sexagesimal": centre_dec_sexagesimal,
            "ra_microarcsec": centre_ra_microarcsec,
            "dec_microarcsec": centre_dec_microarcsec,
        }
    )
    values = coded_values(
        code,
        status=status,
        exposure_id=vn.optional_id(exposure_id, "exposure_id"),
        product_code=vt.optional_code(product_code, "product_code"),
        reference_catalogue=vt.require_text(
            reference_catalogue, "reference_catalogue", max_length=200
        ),
        centre_ra_microarcsec=centre_ra,
        centre_dec_microarcsec=centre_dec,
        reference_pixel_x_milli=ac.parse_pixel(
            reference_pixel_x, reference_pixel_x_milli, "reference_pixel_x"
        ),
        reference_pixel_y_milli=ac.parse_pixel(
            reference_pixel_y, reference_pixel_y_milli, "reference_pixel_y"
        ),
        plate_scale_milli_arcsec_per_pixel=ac.parse_plate_scale(
            plate_scale, plate_scale_milli_arcsec_per_pixel
        ),
        rotation_milli_deg=ac.parse_rotation(rotation, rotation_milli_deg),
        rms_milli_arcsec=ac.parse_rms(rms, rms_milli_arcsec),
        matched_stars=matched,
        image_width_pixels=vn.require_int(
            image_width_pixels,
            "image_width_pixels",
            minimum=va.MIN_IMAGE_PIXELS,
            maximum=va.MAX_IMAGE_PIXELS,
        ),
        image_height_pixels=vn.require_int(
            image_height_pixels,
            "image_height_pixels",
            minimum=va.MIN_IMAGE_PIXELS,
            maximum=va.MAX_IMAGE_PIXELS,
        ),
        epoch_micro_year=ac.optional_epoch(epoch, epoch_micro_year),
        notes=vt.optional_text(notes, "notes"),
    )
    if status == "active":
        _require_matched(matched)
    with store.transaction():
        _check_provenance(store, values["exposure_id"], values["product_code"])  # type: ignore[arg-type]
        if status == "active":
            # Insert as draft, supersede incumbents, then flip:
            # the partial unique index never sees two actives.
            row = _insert(store, {**values, "status": "draft"}, actor)
            _supersede_incumbents(store, actor, row)
            update_row(store, "astrometric_solutions", code, status="active")
            store.audit_action(actor, "astrometric_solution.activate", code, via="create")
            return enrich_solution(
                store.fetch("astrometric_solutions", code, "astrometric_solution")
            )
        return _insert(
            store,
            values,
            actor,
            reference_catalogue=values["reference_catalogue"],
            matched_stars=values["matched_stars"],
        )


def get_solution(store: Store, code: str) -> Row:
    """One solution by code, enriched."""
    return _get(store, code)


def list_solutions(
    store: Store, page: Page | None = None, **filters: object
) -> tuple[list[Row], int]:
    """Paged solutions; a named exposure or product must exist."""
    exposure_id = filters.get("exposure_id")
    if exposure_id is not None:
        fetch_by_id(store, "exposures", vn.require_id(exposure_id, "exposure_id"), "exposure")  # type: ignore[arg-type]
    return _list(store, page, **filters)


def update_solution(
    store: Store,
    *,
    actor: str,
    code: str,
    reference_catalogue: str | None = None,
    matched_stars: int | None = None,
    rms: str | int | None = None,
    rms_milli_arcsec: int | None = None,
    notes: str | None = None,
) -> Row:
    """Correct a draft's evidence fields, or any solution's notes."""
    actor, code = vt.require_actor_code(actor, code)
    changes: dict[str, object] = {}
    if reference_catalogue is not None:
        changes["reference_catalogue"] = vt.require_text(
            reference_catalogue, "reference_catalogue", max_length=200
        )
    if matched_stars is not None:
        changes["matched_stars"] = vn.require_int(
            matched_stars, "matched_stars", minimum=0, maximum=va.MAX_MATCHED_STARS
        )
    if rms is not None or rms_milli_arcsec is not None:
        changes["rms_milli_arcsec"] = ac.parse_rms(rms, rms_milli_arcsec)
    add_notes_change(changes, notes)
    require_changes(changes)
    with store.transaction():
        row = store.fetch("astrometric_solutions", code, "astrometric_solution")
        evidence = set(changes) - {"notes"}
        if evidence and row["status"] != "draft":
            raise state(
                "solution_frozen",
                f"solution {code} is {row['status']}; its evidence fields are frozen "
                "(record a new solution instead)",
            )
        return enrich_solution(
            apply_update(
                store,
                actor,
                code,
                changes,
                "astrometric_solution.update",
                {"fields": sorted(changes)},
                table="astrometric_solutions",
                label="astrometric_solution",
            )
        )


def activate_solution(store: Store, *, actor: str, code: str) -> Row:
    """Activate a draft or superseded solution, superseding incumbents."""
    actor, code = vt.require_actor_code(actor, code)
    with store.transaction():
        row = store.fetch("astrometric_solutions", code, "astrometric_solution")
        if row["status"] == "active":
            raise state("solution_already_active", f"solution {code} is already active")
        _require_matched(int(row["matched_stars"]))
        superseded = _supersede_incumbents(store, actor, row)
        update_row(store, "astrometric_solutions", code, status="active")
        store.audit_action(actor, "astrometric_solution.activate", code, superseded=superseded)
        result = enrich_solution(store.fetch("astrometric_solutions", code, "astrometric_solution"))
        result["superseded"] = superseded
        return result


def supersede_solution(store: Store, *, actor: str, code: str) -> Row:
    """Retire an active solution, or abandon a draft, to superseded."""
    actor, code = vt.require_actor_code(actor, code)
    with store.transaction():
        row = store.fetch("astrometric_solutions", code, "astrometric_solution")
        if row["status"] == "superseded":
            raise state("solution_already_superseded", f"solution {code} is already superseded")
        update_row(store, "astrometric_solutions", code, status="superseded")
        store.audit_action(actor, "astrometric_solution.supersede", code, from_status=row["status"])
        return enrich_solution(store.fetch("astrometric_solutions", code, "astrometric_solution"))


def active_solution(
    store: Store, *, exposure_id: int | None = None, product_code: str | None = None
) -> Row:
    """The active solution for one exposure or product, if one stands."""
    if (exposure_id is None) == (product_code is None):
        raise state(
            "ambiguous_solution_scope",
            "give exactly one of exposure_id or product_code",
        )
    if exposure_id is not None:
        fetch_by_id(store, "exposures", vn.require_id(exposure_id, "exposure_id"), "exposure")
        row = store.query_one(
            "SELECT * FROM astrometric_solutions " "WHERE exposure_id = ? AND status = 'active'",
            (exposure_id,),
        )
        scope = f"exposure {exposure_id}"
    else:
        product_code = vt.require_code(product_code, "product_code")
        store.fetch("data_products", product_code, "product")
        row = store.query_one(
            "SELECT * FROM astrometric_solutions " "WHERE product_code = ? AND status = 'active'",
            (product_code,),
        )
        scope = f"product {product_code}"
    if row is None:
        raise missing("active_solution_not_found", f"no active astrometric solution for {scope}")
    return enrich_solution(row)
