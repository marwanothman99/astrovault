"""CLI surface for exposures, data products, and the archive.

Partial-answer commands: ``product access`` exits 1 while a product is
embargoed (withdrawn is a typed error, also exit 1), and ``archive
verify`` exits 1 when reconciliation finds problems. Both still print
their full report.
"""

from __future__ import annotations

import argparse
from typing import Any

from astrovault import archive, archive_reports, exposures, products
from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import vocab_registry as vr
from astrovault.validation_dates import utc_now


def _on_date(args: argparse.Namespace) -> str:
    """Embargo/access date: explicit --on, else today (UTC)."""
    return str(args.on_date) if args.on_date else utc_now().date().isoformat()


def register_data(subparsers: Any) -> None:
    _exposures(subparsers)
    _products(subparsers)
    _archive(subparsers)


def _exposures(subparsers: Any) -> None:
    cg.registry_group(
        subparsers,
        "exposure",
        "exposures taken during observing runs",
        cmd.mutate(
            "create",
            "plan an exposure inside a run window",
            exposures.create_exposure,
            (
                ca.req("--run", "run_code"),
                ca.target_arg(),
                ca.instrument_arg(),
                ca.req("--started-at", "started_at"),
                ca.int_arg("--duration-seconds", dest="duration_seconds"),
                ca.choice("--filter", vr.EXPOSURE_FILTERS, dest="filter_name"),
                ca.arg(
                    "--readout-mode", default=None, choices=vr.READOUT_MODES, dest="readout_mode"
                ),
                ca.opt("--config", "config_code"),
                ca.opt("--seeing-arcsec", "seeing_arcsec"),
                ca.opt("--airmass"),
                ca.NOTES,
            ),
        ),
        cmd.row_command(
            "show",
            "show one exposure",
            exposures.get_exposure,
            (ca.ID,),
            fields={"exposure_id": "id"},
        ),
        cmd.paged_command(
            "list",
            "list exposures",
            exposures.list_exposures,
            (
                ca.opt("--run", "run_code"),
                ca.target_arg(required=False),
                ca.instrument_arg(required=False),
                ca.choice("--status", vr.EXPOSURE_STATUSES),
                ca.opt("--config", "config_code"),
            ),
        ),
        cmd.mutate(
            "capture",
            "mark an exposure captured",
            exposures.capture_exposure,
            (ca.ID, ca.opt("--seeing-arcsec", "seeing_arcsec"), ca.opt("--airmass"), ca.NOTES),
            fields={"exposure_id": "id"},
        ),
        cmd.mutate(
            "fail",
            "mark an exposure failed",
            exposures.fail_exposure,
            (ca.ID, ca.REASON),
            fields={"exposure_id": "id"},
        ),
    )


def _products(subparsers: Any) -> None:
    cg.registry_group(
        subparsers,
        "product",
        "data products and lineage",
        cmd.mutate(
            "create",
            "register a data product",
            products.create_product,
            (
                ca.CODE,
                ca.choice("--type", vr.PRODUCT_TYPES, required=True, dest="product_type"),
                ca.req("--pipeline", "pipeline_name"),
                ca.req("--pipeline-version", "pipeline_version"),
                ca.req("--file", "file_path"),
                ca.int_arg("--size-bytes", required=True, dest="size_bytes"),
                ca.req("--checksum", "checksum_sha256"),
                ca.int_arg("--exposure", dest="exposure_id"),
                ca.opt("--run", "run_code"),
                ca.opt("--proprietary-until", "proprietary_until"),
                ca.opt("--derived-from", "derived_from_code"),
                ca.NOTES,
            ),
        ),
        cmd.show_command("product", products.get_product),
        cmd.list_command(
            "products",
            products.list_products,
            extra_args=(
                ca.choice("--type", vr.PRODUCT_TYPES, dest="product_type"),
                ca.opt("--run", "run_code"),
            ),
        ),
        cmd.code_mutate("validate", "mark a product validated", products.validate_product),
        cmd.code_mutate(
            "withdraw",
            "withdraw a product (frees archive capacity)",
            archive.withdraw_product,
            ca.REASON,
        ),
        cmd.code_read("lineage", "show a product and its ancestor chain", products.product_lineage),
        cmd.code_read(
            "access",
            "public or embargoed on a date (exit 1 while embargoed/withdrawn)",
            products.product_access,
            ca.opt("--on", "on_date"),
            derived={"on_date": _on_date},
            exit_code=cmd.exit_unless("public"),
        ),
    )


def _archive(subparsers: Any) -> None:
    cg.registry_group(
        subparsers,
        "archive",
        "archive locations, archiving, search, embargo, verification",
        cmd.mutate(
            "location-create",
            "register an archive location",
            archive.create_archive_location,
            (
                ca.CODE,
                ca.NAME,
                ca.choice("--medium", vr.ARCHIVE_MEDIA, required=True),
                ca.int_arg("--capacity-bytes", required=True, dest="capacity_bytes"),
                ca.NOTES,
            ),
        ),
        cmd.row_command(
            "location-show",
            "show one archive location",
            archive.get_archive_location,
            (ca.CODE,),
        ),
        cmd.list_command(
            "archive locations",
            archive.list_archive_locations,
            extra_args=(ca.choice("--medium", vr.ARCHIVE_MEDIA),),
            name="location-list",
        ),
        cmd.code_mutate(
            "location-status",
            "change an archive location status",
            archive.set_archive_location_status,
            ca.arg("status", choices=vr.ARCHIVE_LOCATION_STATUSES),
        ),
        cmd.code_mutate(
            "add",
            "archive a validated product at a location",
            archive.archive_product,
            ca.req("--location", "location_code"),
        ),
        cmd.paged_command(
            "search",
            "search archived and unarchived products",
            archive_reports.archive_search,
            (
                ca.target_arg(required=False),
                ca.opt("--run", "run_code"),
                ca.choice("--type", vr.PRODUCT_TYPES, dest="product_type"),
                ca.opt("--status"),
                ca.opt("--location", "location_code"),
                ca.opt("--from", "from_date"),
                ca.opt("--to", "to_date"),
            ),
        ),
        cmd.read_command(
            "embargo",
            "public vs embargoed product counts and bytes",
            archive_reports.embargo_report,
            (ca.opt("--on", "on_date"),),
            derived={"on_date": _on_date},
        ),
        cmd.partial_report(
            "verify",
            "reconcile checksums, lineage, and capacity (exit 1 on problems)",
            archive_reports.archive_verify,
            paged=False,
        ),
    )
