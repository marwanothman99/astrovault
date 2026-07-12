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

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import copies, fixity, media_migrations, preservation
from astrovault.vocab_registry import COPY_ROLES, FIXITY_STATUSES, PRESERVATION_POLICY_STATUSES

_PRODUCT = ca.req("--product", "product_code")
_PRODUCT_OPT = ca.opt("--product", "product_code")
_LOCATION = ca.req("--location", "location_code")
_LOCATION_OPT = ca.opt("--location", "location_code")
_POLICY = ca.req("--policy", "policy_code")
_POLICY_OPT = ca.opt("--policy", "policy_code")


def register_preservation(subparsers: Any) -> None:
    _policies(subparsers)
    _copies(subparsers)
    _fixity(subparsers)
    _media_migrations(subparsers)


def _policies(subparsers: Any) -> None:
    cg.registry_group(
        subparsers,
        "preservation",
        "preservation policies, assignment, compliance, refresh-due",
        cmd.mutate(
            "create",
            "create a preservation policy",
            preservation.create_policy,
            (
                ca.CODE,
                ca.NAME,
                ca.int_arg("--fixity-interval-days", required=True, dest="fixity_interval_days"),
                ca.int_arg("--media-refresh-years", required=True, dest="media_refresh_years"),
                ca.int_arg("--copies-required", required=True, dest="copies_required"),
                ca.NOTES,
            ),
        ),
        *cg.entity_commands(
            cg.Entity(
                "preservation policy",
                "preservation policies",
                preservation.get_policy,
                preservation.list_policies,
                PRESERVATION_POLICY_STATUSES,
                preservation.set_policy_status,
            )
        ),
        cmd.mutate(
            "assign",
            "assign a product to a preservation policy",
            preservation.assign_policy,
            (_PRODUCT, _POLICY),
        ),
        cmd.mutate(
            "unassign",
            "remove a product's preservation policy assignment",
            preservation.assign_policy,
            (_PRODUCT,),
            derived={"policy_code": lambda _args: None},
        ),
        cmd.partial_report(
            "compliance",
            "replication compliance (exit 1 while non-compliant)",
            preservation.compliance_report,
            (_POLICY_OPT,),
        ),
        cmd.partial_report(
            "refresh-due",
            "locations due for media refresh (exit 1 while holding copies)",
            preservation.refresh_due_report,
            (_POLICY, ca.opt("--as-of", "as_of")),
        ),
    )


def _copies(subparsers: Any) -> None:
    cg.registry_group(
        subparsers,
        "copy",
        "product copy ledger (primary, replica, offsite)",
        cmd.mutate(
            "register",
            "register a replica/offsite copy (charges destination capacity)",
            copies.register_copy,
            (
                _PRODUCT,
                _LOCATION,
                ca.choice("--role", COPY_ROLES, required=True, dest="copy_role"),
                ca.NOTES,
            ),
        ),
        cmd.read_command(
            "show",
            "show one product copy",
            copies.get_copy,
            (_PRODUCT, _LOCATION),
            kind="row",
        ),
        cmd.paged_command(
            "list",
            "list product copies",
            copies.list_copies,
            (
                _PRODUCT_OPT,
                _LOCATION_OPT,
                ca.choice("--role", COPY_ROLES, dest="copy_role"),
                ca.choice("--fixity-status", FIXITY_STATUSES, dest="fixity_status"),
            ),
        ),
        cmd.mutate(
            "remove",
            "remove a replica/offsite copy (frees its bytes)",
            copies.remove_copy,
            (_PRODUCT, _LOCATION, ca.REASON),
        ),
    )


def _fixity(subparsers: Any) -> None:
    cg.registry_group(
        subparsers,
        "fixity",
        "fixity audits of due copies",
        cmd.mutate_report(
            "audit",
            "run a fixity audit (exit 1 on any mismatch/missing)",
            fixity.run_fixity_audit,
            (
                ca.CODE,
                _POLICY,
                ca.opt("--root"),
                ca.arg("--all", action="store_true", dest="check_all"),
                ca.opt("--at"),
                ca.int_arg("--limit", default=100),
                ca.NOTES,
            ),
            exit_code=cmd.exit_unless("ok"),
        ),
        cmd.show_command("fixity audit", fixity.get_audit),
        cmd.list_command(
            "fixity audits",
            fixity.list_audits,
            extra_args=(_POLICY_OPT,),
        ),
    )


def _media_migrations(subparsers: Any) -> None:
    cg.registry_group(
        subparsers,
        "media-migration",
        "migrate copies off aging archive locations",
        cmd.mutate(
            "plan",
            "plan a media migration from one location to another",
            media_migrations.plan_migration,
            (
                ca.CODE,
                ca.req("--from", "from_location_code"),
                ca.req("--to", "to_location_code"),
                _POLICY_OPT,
                ca.arg("--force", action="store_true"),
                ca.NOTES,
            ),
        ),
        cmd.mutate_report(
            "execute",
            "execute or resume a media migration (exit 1 if it fails part-way)",
            media_migrations.execute_migration,
            (ca.CODE, ca.int_arg("--batch-size", default=100, dest="batch_size")),
            exit_code=cmd.exit_unless("ok"),
        ),
        cmd.code_mutate(
            "cancel",
            "cancel a planned or failed media migration",
            media_migrations.cancel_migration,
            ca.REASON,
        ),
        cmd.show_command("media migration", media_migrations.get_migration),
        cmd.list_command(
            "media migrations",
            media_migrations.list_migrations,
            extra_args=(
                ca.opt("--from", "from_location_code"),
                ca.opt("--to", "to_location_code"),
                _POLICY_OPT,
            ),
        ),
    )
