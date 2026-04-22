"""CLI declarations for ``astrometry``, ``position``, ``crossmatch``.

Declarations only; domain rules live in the astrometry modules.
Solution and measurement mutations are observing-programme
actions under ``scheduling``, like photometry recording.
Partial answers exit 1 with the full payload: a proper-motion
or parallax fit while outliers stand (or the parallax is
non-positive), a cross-match while ambiguous counterparts
stand, and a nearest-neighbour search with nothing inside the
radius. Frame conversion and precession are reads that happen
to live in the astrometry group, where an operator looking for
them will look.
"""

from __future__ import annotations

from typing import Any

from astrovault import astrometric_solutions as solutions
from astrovault import cli_astrometry_args as aa
from astrovault import cli_common as cc
from astrovault import crossmatch, parallax, position_measurements, proper_motion
from astrovault import reference_frames as frames
from astrovault import solution_transforms as transforms
from astrovault import vocab_astrometry as va

_FIT_FILTER_ARGS = (aa.INCLUDE_SUSPECT, aa.METHOD_OPT, cc.instrument_arg(required=False))


def _distance(store: Any, **kwargs: Any) -> dict[str, object]:
    """Distance report; the store is unused, the shape is the CLI's."""
    return parallax.distance_report(**kwargs)


def _astrometry_group(subparsers: Any) -> None:
    """Solutions, transforms, frame conversion, precession."""
    cc.scheduling_group(
        subparsers,
        "astrometry",
        "astrometric solutions, WCS transforms, reference frames",
        cc.mutate(
            "create",
            "record an astrometric solution (draft unless --status active)",
            solutions.create_solution,
            (
                cc.CODE,
                cc.req("--reference-catalogue", "reference_catalogue"),
                *aa.CENTRE_ARGS,
                *aa.REFERENCE_PIXEL_ARGS,
                *aa.PLATE_SCALE_ARGS,
                *aa.ROTATION_ARGS,
                *aa.RMS_ARGS,
                cc.int_arg("--matched-stars", required=True, dest="matched_stars"),
                cc.int_arg("--image-width", required=True, dest="image_width_pixels"),
                cc.int_arg("--image-height", required=True, dest="image_height_pixels"),
                cc.int_arg("--exposure-id", dest="exposure_id"),
                cc.opt("--product", "product_code"),
                *aa.EPOCH_ARGS,
                aa.STATUS_CREATE,
                cc.NOTES,
            ),
        ),
        cc.row_command("show", "show one astrometric solution", solutions.get_solution, (cc.CODE,)),
        cc.list_command(
            "astrometric solutions",
            solutions.list_solutions,
            extra_args=(
                cc.int_arg("--exposure-id", dest="exposure_id"),
                cc.opt("--product", "product_code"),
            ),
        ),
        cc.mutate(
            "update",
            "correct a draft solution's evidence, or any solution's notes",
            solutions.update_solution,
            (
                cc.CODE,
                cc.opt("--reference-catalogue", "reference_catalogue"),
                cc.int_arg("--matched-stars", dest="matched_stars"),
                *aa.RMS_ARGS,
                aa.NOTES_OPT,
            ),
        ),
        cc.mutate(
            "activate",
            "activate a solution, superseding the incumbent atomically",
            solutions.activate_solution,
            (cc.CODE,),
        ),
        cc.mutate(
            "supersede",
            "retire an active solution or abandon a draft",
            solutions.supersede_solution,
            (cc.CODE,),
        ),
        cc.row_command(
            "active",
            "show the active solution for an exposure or product",
            solutions.active_solution,
            (cc.int_arg("--exposure-id", dest="exposure_id"), cc.opt("--product", "product_code")),
        ),
        cc.read_command(
            "pixel-to-sky",
            "sky position of one pixel through a solution",
            transforms.pixel_to_sky_report,
            (cc.CODE, *aa.PIXEL_ARGS),
        ),
        cc.read_command(
            "sky-to-pixel",
            "pixel of one sky position through a solution",
            transforms.sky_to_pixel_report,
            (cc.CODE, *aa.SKY_ARGS),
        ),
        cc.read_command(
            "footprint",
            "field footprint corners, centre, and area",
            transforms.footprint_report,
            (cc.CODE,),
        ),
        cc.read_command(
            "convert",
            "convert a position between equatorial/galactic/ecliptic frames",
            frames.convert_position,
            (
                cc.choice("--from", va.FRAME_NAMES, required=True, dest="from_frame"),
                cc.choice("--to", va.FRAME_NAMES, required=True, dest="to_frame"),
                *aa.LON_LAT_ARGS,
                *aa.EPOCH_ARGS,
            ),
        ),
        cc.read_command(
            "precess",
            "precess a mean equatorial position between epochs",
            frames.precess_position,
            (*aa.SKY_ARGS, *aa.FROM_EPOCH_ARGS, *aa.TO_EPOCH_ARGS),
        ),
    )


def _position_group(subparsers: Any) -> None:
    """Measurements, proper motion, parallax, distance."""
    cc.scheduling_group(
        subparsers,
        "position",
        "position measurements, proper motion, and parallax",
        cc.mutate(
            "record",
            "record one position measurement (absolute or offsets)",
            position_measurements.record_measurement,
            (
                cc.target_arg(),
                *aa.EPOCH_ARGS,
                *aa.SKY_ARGS,
                *aa.OFFSET_ARGS,
                *aa.UNCERTAINTY_ARGS,
                cc.instrument_arg(required=False),
                aa.METHOD_REQ,
                aa.QUALITY_RECORD,
                aa.SOLUTION_OPT,
                cc.NOTES,
            ),
        ),
        cc.row_command(
            "show",
            "show one position measurement",
            position_measurements.get_measurement,
            (cc.ID,),
            fields={"measurement_id": "id"},
        ),
        cc.paged_command(
            "list",
            "list position measurements, epoch order",
            position_measurements.list_measurements,
            (
                cc.target_arg(required=False),
                cc.instrument_arg(required=False),
                aa.METHOD_OPT,
                aa.QUALITY_OPT,
            ),
        ),
        cc.mutate(
            "update",
            "correct a measurement's quality flag or notes",
            position_measurements.update_measurement,
            (cc.ID, aa.QUALITY_OPT, aa.NOTES_OPT),
            fields={"measurement_id": "id"},
        ),
        cc.partial_report(
            "pm-fit",
            "proper-motion fit (exit 1 while outliers stand)",
            proper_motion.fit_proper_motion,
            (cc.target_arg(), *aa.REFERENCE_EPOCH_ARGS, *_FIT_FILTER_ARGS),
            paged=False,
        ),
        cc.read_command(
            "predict",
            "predicted position at an epoch from the proper-motion fit",
            proper_motion.predict_position,
            (cc.target_arg(), *aa.EPOCH_ARGS, *_FIT_FILTER_ARGS),
        ),
        cc.partial_report(
            "parallax-fit",
            "joint proper-motion + parallax fit (exit 1 if not ok)",
            parallax.fit_parallax,
            (cc.target_arg(), *aa.REFERENCE_EPOCH_ARGS, *_FIT_FILTER_ARGS),
            paged=False,
        ),
        cc.read_command(
            "distance",
            "distance and modulus from a stated parallax",
            _distance,
            (*aa.PARALLAX_ARGS, *aa.APPARENT_MAGNITUDE_ARGS),
        ),
    )


def _crossmatch_group(subparsers: Any) -> None:
    """Positional matching between lists/catalogues."""
    cc.scheduling_group(
        subparsers,
        "crossmatch",
        "positional cross-matching of target lists and catalogues",
        cc.partial_report(
            "targets",
            "cross-match two lists/catalogues (exit 1 while ambiguous)",
            crossmatch.crossmatch_targets,
            (
                cc.opt("--left-targets", "left_targets"),
                cc.opt("--left-catalogue", "left_catalogue"),
                cc.opt("--right-targets", "right_targets"),
                cc.opt("--right-catalogue", "right_catalogue"),
                *aa.RADIUS_ARGS,
            ),
            paged=False,
        ),
        cc.partial_report(
            "nearest",
            "nearest counterpart of one target (exit 1 if none in radius)",
            crossmatch.nearest_neighbour,
            (
                cc.target_arg(),
                cc.opt("--right-targets", "right_targets"),
                cc.opt("--right-catalogue", "right_catalogue"),
                *aa.RADIUS_ARGS,
            ),
            paged=False,
        ),
    )


def register_astrometry(subparsers: Any) -> None:
    """Register astrometry, position, and crossmatch groups."""
    _astrometry_group(subparsers)
    _position_group(subparsers)
    _crossmatch_group(subparsers)
