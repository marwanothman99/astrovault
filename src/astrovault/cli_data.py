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
from astrovault import cli_common as cc
from astrovault.declarations import (
    ARCHIVE_LOCATION_STATUSES,
    ARCHIVE_MEDIA,
    EXPOSURE_FILTERS,
    EXPOSURE_STATUSES,
    PRODUCT_TYPES,
    READOUT_MODES,
)
from astrovault.validation import utc_now


def _on_date(args: argparse.Namespace) -> str:
    """Embargo/access date: explicit --on, else today (UTC)."""
    return str(args.on_date) if args.on_date else utc_now().date().isoformat()


def register_data(subparsers: Any) -> None:
    _exposures(subparsers)
    _products(subparsers)
    _archive(subparsers)


def _exposures(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "exposure",
        "exposures taken during observing runs",
        cc.Command(
            "create",
            "plan an exposure inside a run window",
            exposures.create_exposure,
            args=(
                cc.req("--run", "run_code"),
                cc.target_arg(),
                cc.instrument_arg(),
                cc.req("--started-at", "started_at"),
                cc.int_arg("--duration-seconds", required=True, dest="duration_seconds"),
                cc.choice("--filter", EXPOSURE_FILTERS, required=True, dest="filter_name"),
                cc.arg(
                    "--readout-mode", default="slow", choices=READOUT_MODES, dest="readout_mode"
                ),
                cc.opt("--seeing-arcsec", "seeing_arcsec"),
                cc.opt("--airmass"),
                cc.NOTES,
            ),
        ),
        cc.read_command(
            "show",
            "show one exposure",
            exposures.get_exposure,
            args=(cc.ID,),
            fields={"exposure_id": "id"},
            kind="row",
        ),
        cc.paged_command(
            "list",
            "list exposures",
            exposures.list_exposures,
            args=(
                cc.opt("--run", "run_code"),
                cc.target_arg(required=False),
                cc.instrument_arg(required=False),
                cc.choice("--status", EXPOSURE_STATUSES),
            ),
            fields={
                "run_code": "run_code",
                "target_code": "target_code",
                "instrument_code": "instrument_code",
                "status": "status",
            },
        ),
        cc.Command(
            "capture",
            "mark an exposure captured",
            exposures.capture_exposure,
            args=(
                cc.ID,
                cc.opt("--seeing-arcsec", "seeing_arcsec"),
                cc.opt("--airmass"),
                cc.NOTES,
            ),
            fields={
                "exposure_id": "id",
                "seeing_arcsec": "seeing_arcsec",
                "airmass": "airmass",
                "notes": "notes",
            },
        ),
        cc.Command(
            "fail",
            "mark an exposure failed",
            exposures.fail_exposure,
            args=(cc.ID, cc.REASON),
            fields={"exposure_id": "id", "reason": "reason"},
        ),
        permission="registry-write",
    )


def _products(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "product",
        "data products and lineage",
        cc.Command(
            "create",
            "register a data product",
            products.create_product,
            args=(
                cc.CODE,
                cc.choice("--type", PRODUCT_TYPES, required=True, dest="product_type"),
                cc.req("--pipeline", "pipeline_name"),
                cc.req("--pipeline-version", "pipeline_version"),
                cc.req("--file", "file_path"),
                cc.int_arg("--size-bytes", required=True, dest="size_bytes"),
                cc.req("--checksum", "checksum_sha256"),
                cc.int_arg("--exposure", dest="exposure_id"),
                cc.opt("--run", "run_code"),
                cc.opt("--proprietary-until", "proprietary_until"),
                cc.opt("--derived-from", "derived_from_code"),
                cc.NOTES,
            ),
        ),
        cc.show_command("product", products.get_product),
        cc.list_command(
            "products",
            products.list_products,
            extra_args=(
                cc.choice("--type", PRODUCT_TYPES, dest="product_type"),
                cc.opt("--run", "run_code"),
            ),
        ),
        cc.Command(
            "validate",
            "mark a product validated",
            products.validate_product,
            args=(cc.CODE,),
        ),
        cc.Command(
            "withdraw",
            "withdraw a product (frees archive capacity)",
            archive.withdraw_product,
            args=(cc.CODE, cc.REASON),
        ),
        cc.read_command(
            "lineage",
            "show a product and its ancestor chain",
            products.product_lineage,
            args=(cc.CODE,),
        ),
        cc.read_command(
            "access",
            "public or embargoed on a date (exit 1 while embargoed/withdrawn)",
            products.product_access,
            args=(cc.CODE, cc.opt("--on", "on_date")),
            fields={"code": "code"},
            derived={"on_date": _on_date},
            exit_code=cc.exit_unless("public"),
        ),
        permission="registry-write",
    )


def _archive(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "archive",
        "archive locations, archiving, search, embargo, verification",
        cc.Command(
            "location-create",
            "register an archive location",
            archive.create_archive_location,
            args=(
                cc.CODE,
                cc.NAME,
                cc.choice("--medium", ARCHIVE_MEDIA, required=True),
                cc.int_arg("--capacity-bytes", required=True, dest="capacity_bytes"),
                cc.NOTES,
            ),
        ),
        cc.read_command(
            "location-show",
            "show one archive location",
            archive.get_archive_location,
            args=(cc.CODE,),
            kind="row",
        ),
        cc.list_command(
            "archive locations",
            archive.list_archive_locations,
            extra_args=(cc.choice("--medium", ARCHIVE_MEDIA),),
            name="location-list",
        ),
        cc.Command(
            "location-status",
            "change an archive location status",
            archive.set_archive_location_status,
            args=(cc.CODE, cc.arg("status", choices=ARCHIVE_LOCATION_STATUSES)),
        ),
        cc.Command(
            "add",
            "archive a validated product at a location",
            archive.archive_product,
            args=(cc.CODE, cc.req("--location", "location_code")),
            fields={"code": "code", "location_code": "location_code"},
        ),
        cc.paged_command(
            "search",
            "search archived and unarchived products",
            archive_reports.archive_search,
            args=(
                cc.target_arg(required=False),
                cc.opt("--run", "run_code"),
                cc.choice("--type", PRODUCT_TYPES, dest="product_type"),
                cc.opt("--status"),
                cc.opt("--location", "location_code"),
                cc.opt("--from", "from_date"),
                cc.opt("--to", "to_date"),
            ),
            fields={
                "target_code": "target_code",
                "run_code": "run_code",
                "product_type": "product_type",
                "status": "status",
                "location_code": "location_code",
                "from_date": "from_date",
                "to_date": "to_date",
            },
        ),
        cc.read_command(
            "embargo",
            "public vs embargoed product counts and bytes",
            archive_reports.embargo_report,
            args=(cc.opt("--on", "on_date"),),
            fields={},
            derived={"on_date": _on_date},
        ),
        cc.read_command(
            "verify",
            "reconcile checksums, lineage, and capacity (exit 1 on problems)",
            archive_reports.archive_verify,
            exit_code=cc.exit_unless("ok"),
        ),
        permission="registry-write",
    )
