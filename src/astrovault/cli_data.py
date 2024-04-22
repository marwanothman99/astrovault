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
                cc.arg("--run", required=True, dest="run_code"),
                cc.arg("--target", required=True, dest="target_code"),
                cc.arg("--instrument", required=True, dest="instrument_code"),
                cc.arg("--started-at", required=True, dest="started_at"),
                cc.arg("--duration-seconds", type=int, required=True, dest="duration_seconds"),
                cc.arg("--filter", required=True, choices=EXPOSURE_FILTERS, dest="filter_name"),
                cc.arg(
                    "--readout-mode", default="slow", choices=READOUT_MODES, dest="readout_mode"
                ),
                cc.arg("--seeing-arcsec", default=None, dest="seeing_arcsec"),
                cc.arg("--airmass", default=None),
                cc.arg("--notes", default=""),
            ),
            permission="registry-write",
        ),
        cc.Command(
            "show",
            "show one exposure",
            exposures.get_exposure,
            args=(cc.arg("id", type=int),),
            fields={"exposure_id": "id"},
            mutating=False,
            permission="read",
        ),
        cc.paged_command(
            "list",
            "list exposures",
            exposures.list_exposures,
            args=(
                cc.arg("--run", default=None, dest="run_code"),
                cc.arg("--target", default=None, dest="target_code"),
                cc.arg("--instrument", default=None, dest="instrument_code"),
                cc.arg("--status", default=None, choices=EXPOSURE_STATUSES),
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
                cc.arg("id", type=int),
                cc.arg("--seeing-arcsec", default=None, dest="seeing_arcsec"),
                cc.arg("--airmass", default=None),
                cc.arg("--notes", default=""),
            ),
            fields={
                "exposure_id": "id",
                "seeing_arcsec": "seeing_arcsec",
                "airmass": "airmass",
                "notes": "notes",
            },
            permission="registry-write",
        ),
        cc.Command(
            "fail",
            "mark an exposure failed",
            exposures.fail_exposure,
            args=(cc.arg("id", type=int), cc.arg("--reason", default="")),
            fields={"exposure_id": "id", "reason": "reason"},
            permission="registry-write",
        ),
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
                cc.arg("code"),
                cc.arg("--type", required=True, choices=PRODUCT_TYPES, dest="product_type"),
                cc.arg("--pipeline", required=True, dest="pipeline_name"),
                cc.arg("--pipeline-version", required=True, dest="pipeline_version"),
                cc.arg("--file", required=True, dest="file_path"),
                cc.arg("--size-bytes", type=int, required=True, dest="size_bytes"),
                cc.arg("--checksum", required=True, dest="checksum_sha256"),
                cc.arg("--exposure", type=int, default=None, dest="exposure_id"),
                cc.arg("--run", default=None, dest="run_code"),
                cc.arg("--proprietary-until", default=None, dest="proprietary_until"),
                cc.arg("--derived-from", default=None, dest="derived_from_code"),
                cc.arg("--notes", default=""),
            ),
            permission="registry-write",
        ),
        cc.show_command("product", products.get_product),
        cc.list_command(
            "products",
            products.list_products,
            extra_args=(
                cc.arg("--type", default=None, choices=PRODUCT_TYPES, dest="product_type"),
                cc.arg("--run", default=None, dest="run_code"),
            ),
        ),
        cc.Command(
            "validate",
            "mark a product validated",
            products.validate_product,
            args=(cc.arg("code"),),
            permission="registry-write",
        ),
        cc.Command(
            "withdraw",
            "withdraw a product (frees archive capacity)",
            archive.withdraw_product,
            args=(cc.arg("code"), cc.arg("--reason", default="")),
            permission="registry-write",
        ),
        cc.Command(
            "lineage",
            "show a product and its ancestor chain",
            products.product_lineage,
            args=(cc.arg("code"),),
            mutating=False,
            kind="report",
            permission="read",
        ),
        cc.Command(
            "access",
            "public or embargoed on a date (exit 1 while embargoed/withdrawn)",
            products.product_access,
            args=(cc.arg("code"), cc.arg("--on", default=None, dest="on_date")),
            fields={"code": "code"},
            derived={"on_date": _on_date},
            mutating=False,
            kind="report",
            exit_code=cc.exit_unless("public"),
            permission="read",
        ),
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
                cc.arg("code"),
                cc.arg("--name", required=True),
                cc.arg("--medium", required=True, choices=ARCHIVE_MEDIA),
                cc.arg("--capacity-bytes", type=int, required=True, dest="capacity_bytes"),
                cc.arg("--notes", default=""),
            ),
            permission="registry-write",
        ),
        cc.Command(
            "location-show",
            "show one archive location",
            archive.get_archive_location,
            args=(cc.arg("code"),),
            mutating=False,
            permission="read",
        ),
        cc.list_command(
            "archive locations",
            archive.list_archive_locations,
            extra_args=(cc.arg("--medium", default=None, choices=ARCHIVE_MEDIA),),
            name="location-list",
        ),
        cc.Command(
            "location-status",
            "change an archive location status",
            archive.set_archive_location_status,
            args=(cc.arg("code"), cc.arg("status", choices=ARCHIVE_LOCATION_STATUSES)),
            permission="registry-write",
        ),
        cc.Command(
            "add",
            "archive a validated product at a location",
            archive.archive_product,
            args=(cc.arg("code"), cc.arg("--location", required=True, dest="location_code")),
            fields={"code": "code", "location_code": "location_code"},
            permission="registry-write",
        ),
        cc.paged_command(
            "search",
            "search archived and unarchived products",
            archive_reports.archive_search,
            args=(
                cc.arg("--target", default=None, dest="target_code"),
                cc.arg("--run", default=None, dest="run_code"),
                cc.arg("--type", default=None, choices=PRODUCT_TYPES, dest="product_type"),
                cc.arg("--status", default=None),
                cc.arg("--location", default=None, dest="location_code"),
                cc.arg("--from", default=None, dest="from_date"),
                cc.arg("--to", default=None, dest="to_date"),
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
        cc.Command(
            "embargo",
            "public vs embargoed product counts and bytes",
            archive_reports.embargo_report,
            args=(cc.arg("--on", default=None, dest="on_date"),),
            fields={},
            derived={"on_date": _on_date},
            mutating=False,
            kind="report",
            permission="read",
        ),
        cc.Command(
            "verify",
            "reconcile checksums, lineage, and capacity (exit 1 on problems)",
            archive_reports.archive_verify,
            mutating=False,
            kind="report",
            exit_code=cc.exit_unless("ok"),
            permission="read",
        ),
    )
