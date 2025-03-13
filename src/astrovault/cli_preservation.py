"""CLI surface for preservation policies, copies, fixity, media migration.

Declarations only; domain rules live in ``preservation``, ``copies``,
``fixity``, and ``media_migrations``. Partial answers exit 1 with the
full payload: replication compliance while any assigned product is
under-replicated or offsite-less, refresh-due while a due location
holds copies, a fixity audit with any mismatch or missing copy, and
a media migration execution that failed part-way (progress persisted,
re-run to resume). Mutations declare the ``registry-write``
permission group.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_common as cc
from astrovault import copies, fixity, media_migrations, preservation
from astrovault.declarations_registry import (
    COPY_ROLES,
    FIXITY_STATUSES,
    PRESERVATION_POLICY_STATUSES,
)

_PRODUCT = cc.req("--product", "product_code")
_PRODUCT_OPT = cc.opt("--product", "product_code")
_LOCATION = cc.req("--location", "location_code")
_LOCATION_OPT = cc.opt("--location", "location_code")
_POLICY = cc.req("--policy", "policy_code")
_POLICY_OPT = cc.opt("--policy", "policy_code")


def register_preservation(subparsers: Any) -> None:
    _policies(subparsers)
    _copies(subparsers)
    _fixity(subparsers)
    _media_migrations(subparsers)


def _policies(subparsers: Any) -> None:
    cc.registry_group(
        subparsers,
        "preservation",
        "preservation policies, assignment, compliance, refresh-due",
        cc.mutate(
            "create",
            "create a preservation policy",
            preservation.create_policy,
            (
                cc.CODE,
                cc.NAME,
                cc.int_arg("--fixity-interval-days", required=True, dest="fixity_interval_days"),
                cc.int_arg("--media-refresh-years", required=True, dest="media_refresh_years"),
                cc.int_arg("--copies-required", required=True, dest="copies_required"),
                cc.NOTES,
            ),
        ),
        *cc.entity_commands(
            "preservation policy",
            "preservation policies",
            preservation.get_policy,
            preservation.list_policies,
            PRESERVATION_POLICY_STATUSES,
            preservation.set_policy_status,
        ),
        cc.mutate(
            "assign",
            "assign a product to a preservation policy",
            preservation.assign_policy,
            (_PRODUCT, _POLICY),
        ),
        cc.mutate(
            "unassign",
            "remove a product's preservation policy assignment",
            preservation.assign_policy,
            (_PRODUCT,),
            derived={"policy_code": lambda _args: None},
        ),
        cc.report_command(
            "compliance",
            "replication compliance (exit 1 while non-compliant)",
            preservation.compliance_report,
            (_POLICY_OPT,),
            exit_code=cc.exit_unless("ok"),
        ),
        cc.report_command(
            "refresh-due",
            "locations due for media refresh (exit 1 while holding copies)",
            preservation.refresh_due_report,
            (_POLICY, cc.opt("--as-of", "as_of")),
            exit_code=cc.exit_unless("ok"),
        ),
    )


def _copies(subparsers: Any) -> None:
    cc.registry_group(
        subparsers,
        "copy",
        "product copy ledger (primary, replica, offsite)",
        cc.mutate(
            "register",
            "register a replica/offsite copy (charges destination capacity)",
            copies.register_copy,
            (
                _PRODUCT,
                _LOCATION,
                cc.choice("--role", COPY_ROLES, required=True, dest="copy_role"),
                cc.NOTES,
            ),
        ),
        cc.read_command(
            "show",
            "show one product copy",
            copies.get_copy,
            (_PRODUCT, _LOCATION),
            kind="row",
        ),
        cc.paged_command(
            "list",
            "list product copies",
            copies.list_copies,
            (
                _PRODUCT_OPT,
                _LOCATION_OPT,
                cc.choice("--role", COPY_ROLES, dest="copy_role"),
                cc.choice("--fixity-status", FIXITY_STATUSES, dest="fixity_status"),
            ),
        ),
        cc.mutate(
            "remove",
            "remove a replica/offsite copy (frees its bytes)",
            copies.remove_copy,
            (_PRODUCT, _LOCATION, cc.REASON),
        ),
    )


def _fixity(subparsers: Any) -> None:
    cc.registry_group(
        subparsers,
        "fixity",
        "fixity audits of due copies",
        cc.mutate_report(
            "audit",
            "run a fixity audit (exit 1 on any mismatch/missing)",
            fixity.run_fixity_audit,
            (
                cc.CODE,
                _POLICY,
                cc.opt("--root"),
                cc.arg("--all", action="store_true", dest="check_all"),
                cc.opt("--at"),
                cc.int_arg("--limit", default=100),
                cc.NOTES,
            ),
            exit_code=cc.exit_unless("ok"),
        ),
        cc.show_command("fixity audit", fixity.get_audit),
        cc.list_command(
            "fixity audits",
            fixity.list_audits,
            extra_args=(_POLICY_OPT,),
        ),
    )


def _media_migrations(subparsers: Any) -> None:
    cc.registry_group(
        subparsers,
        "media-migration",
        "migrate copies off aging archive locations",
        cc.mutate(
            "plan",
            "plan a media migration from one location to another",
            media_migrations.plan_migration,
            (
                cc.CODE,
                cc.req("--from", "from_location_code"),
                cc.req("--to", "to_location_code"),
                _POLICY_OPT,
                cc.arg("--force", action="store_true"),
                cc.NOTES,
            ),
        ),
        cc.mutate_report(
            "execute",
            "execute or resume a media migration (exit 1 if it fails part-way)",
            media_migrations.execute_migration,
            (cc.CODE, cc.int_arg("--batch-size", default=100, dest="batch_size")),
            exit_code=cc.exit_unless("ok"),
        ),
        cc.code_mutate(
            "cancel",
            "cancel a planned or failed media migration",
            media_migrations.cancel_migration,
            cc.REASON,
        ),
        cc.show_command("media migration", media_migrations.get_migration),
        cc.list_command(
            "media migrations",
            media_migrations.list_migrations,
            extra_args=(
                cc.opt("--from", "from_location_code"),
                cc.opt("--to", "to_location_code"),
                _POLICY_OPT,
            ),
        ),
    )
