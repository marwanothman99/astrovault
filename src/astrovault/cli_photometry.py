"""CLI declarations for the ``photometry`` group.

Declarations only; domain rules live in ``photometry_points``,
``photometry_ingest``, and ``comp_stars``. Recording points and
declaring comparison stars are observing-programme actions under
``scheduling``. Partial answers exit 1 with the full payload: a
bulk ingest with any failed row, and a calibration whose
comparison stars were not measured that night.

Permissions and partial exits
-----------------------------
Recording points and declaring comparison stars are
observing-programme actions under ``scheduling``: they are what
an operator does during a night, alongside booking runs and
recording exposures, and they are audited as such. Reads are
reads. The two partial-exit commands -- ingest and calibrate
-- exit 1 with a complete payload when the answer is "applied
with failures" or "cannot calibrate tonight", because a script
driving a pipeline must distinguish those from success without
parsing prose, and from usage errors, which exit 2.

Flag shapes
-----------
Magnitude, uncertainty, and airmass each arrive as an exact-unit
pair declared in the shared argument module, so the decimal and
integer spellings cannot drift between record, comp-add, and
the standard-star commands. The CLI converts nothing; it passes
both spellings to the domain, which refuses ambiguity with a
typed error. That refusal is a domain rule with a code a script
can branch on, not an argparse accident.

The night workflow in one group
------------------------------
Record, ingest, declare comparisons, calibrate: the group's
commands are the order of a photometric night, and the help
text presents them so. An operator learning the system from
``--help`` alone should be able to reconstruct the workflow,
because at the telescope that may be the documentation at hand.

Calibrate is a read with a partial exit
---------------------------------------
Calibration computes over stored points and changes nothing,
so it is a read; its partial exit exists because "cannot
calibrate tonight" must stop a pipeline. Permission and exit
behaviour are separate axes, and this group keeps them so.

Workflow order in help
----------------------
Commands are declared in the order of a photometric night --
record, ingest, comparisons, calibrate -- so the help text
itself teaches the sequence. Alphabetical order would be
tidier and less useful at the telescope.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import cli_photometry_args as pa
from astrovault import comp_stars, photometry_ingest, photometry_points
from astrovault import vocab_photometry as vp
from astrovault.cli_lightcurve import lightcurve_group
from astrovault.cli_standard_stars import standard_star_group


def _photometry_group(subparsers: Any) -> None:
    """Points, bulk ingest, comparison stars, differential calibration."""
    cg.scheduling_group(
        subparsers,
        "photometry",
        "photometry points, comparison stars, differential calibration",
        cmd.mutate(
            "record",
            "record one photometry point (milli-magnitudes stored exact)",
            photometry_points.record_point,
            (
                ca.target_arg(),
                pa.AT_REQ,
                pa.FILTER_REQ,
                *pa.MAGNITUDE_ARGS,
                *pa.UNCERTAINTY_ARGS,
                ca.instrument_arg(),
                ca.int_arg("--exposure-id", dest="exposure_id"),
                ca.arg("--quality", choices=vp.POINT_QUALITIES, default="good"),
                *pa.AIRMASS_ARGS,
                ca.NOTES,
            ),
        ),
        cmd.row_command(
            "show",
            "show one photometry point",
            photometry_points.get_point,
            (ca.ID,),
            fields={"point_id": "id"},
        ),
        cmd.paged_command(
            "list",
            "list photometry points, oldest first",
            photometry_points.list_points,
            (
                ca.target_arg(required=False),
                ca.instrument_arg(required=False),
                pa.FILTER_OPT,
                pa.QUALITY_OPT,
            ),
        ),
        cmd.mutate(
            "update",
            "correct a point's quality flag or notes (measurement is fixed)",
            photometry_points.update_point,
            (ca.ID, pa.QUALITY_OPT, ca.NOTES),
            fields={"point_id": "id"},
        ),
        cmd.mutate_report(
            "ingest",
            "bulk-ingest points from a CSV/JSON-lines file (exit 1 on row failures)",
            photometry_ingest.ingest_points,
            (
                ca.arg("path"),
                ca.choice("--format", photometry_ingest.INGEST_FORMATS, dest="input_format"),
                ca.arg("--skip-invalid", action="store_true", dest="skip_invalid"),
                ca.arg("--dry-run", action="store_true", dest="dry_run"),
            ),
            exit_code=cmd.exit_if("failed"),
        ),
        cmd.mutate(
            "comp-add",
            "declare a comparison star for a target and filter",
            comp_stars.add_comp_star,
            (
                ca.target_arg(),
                ca.req("--comp", "comp_target_code"),
                pa.FILTER_REQ,
                *pa.KNOWN_MAGNITUDE_ARGS,
                ca.NOTES,
            ),
        ),
        cmd.paged_command(
            "comp-list",
            "list comparison-star declarations",
            comp_stars.list_comp_stars,
            (ca.target_arg(required=False), pa.FILTER_OPT),
        ),
        cmd.mutate(
            "comp-update",
            "correct a comparison star's known magnitude or notes",
            comp_stars.update_comp_star,
            (ca.ID, *pa.KNOWN_MAGNITUDE_ARGS, ca.NOTES),
            fields={"comp_id": "id"},
        ),
        cmd.mutate(
            "comp-delete",
            "remove a comparison-star declaration",
            comp_stars.delete_comp_star,
            (ca.ID,),
            fields={"comp_id": "id"},
        ),
        cmd.partial_report(
            "calibrate",
            "differentially calibrate one night (exit 1 if no comp measured)",
            comp_stars.calibrate,
            (ca.target_arg(), pa.FILTER_REQ, ca.instrument_arg(), pa.NIGHT_REQ),
            paged=False,
        ),
    )


def register_photometry(subparsers: Any) -> None:
    """Register photometry, lightcurve, and standard-star groups."""
    _photometry_group(subparsers)
    lightcurve_group(subparsers)
    standard_star_group(subparsers)
