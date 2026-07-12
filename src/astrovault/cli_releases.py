"""CLI surface for data releases and citizen-science classification.

Declarations only; domain rules live in ``releases``,
``release_manifest``, ``classification_projects``, ``subjects``,
``classifications``, ``classification_reports``, and
``classification_import``. Partial answers exit 1 with the full
payload: publishing while items are embargoed (the embargoed items
are listed, nothing changes), verifying a release whose manifest
does not match (or was never published), and a bulk classification
import with any failed row. Mutations declare the ``registry-write``
permission group, except bulk import, which declares ``import`` like
bundle import.

Command groups and their shapes:

- ``release`` manages the publication lifecycle of a product set:
  create and item editing in draft, freeze to lock, publish with the
  embargo gate, withdraw, and the manifest/verify pair that makes a
  published release tamper-evident.
- ``classify-project`` declares the question, the answer vocabulary,
  the retirement count, and the consensus threshold, and reports
  progress in exact basis points.
- ``subject`` creates the items volunteers see, including
  gold-standard subjects with known answers, and owns the expert
  queue and segregated expert verdict.
- ``classification`` records individual votes, bulk-imports vote
  files, and reports classifier agreement, gold accuracy, the
  leaderboard, and weight suggestions.

Reads never require an actor; every mutation does, and the actor is
recorded in the audit trail alongside the classifier identifier for
recorded votes, so an operator entering votes on behalf of
volunteers is distinguishable from the volunteers themselves.
"""

from __future__ import annotations

import argparse
from typing import Any

from astrovault import (
    classification_import,
    classification_projects,
    classification_reports,
    classifications,
    release_manifest,
    releases,
    subjects,
)
from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault.ingest_common import INGEST_FORMATS
from astrovault.vocab_funding_releases import CLASSIFICATION_PROJECT_STATUSES

_PROJECT = ca.req("--project", "project_code")
_PROJECT_OPT = ca.opt("--project", "project_code")
_PRODUCT = ca.req("--product", "product_code")


def _gold_filter(args: argparse.Namespace) -> int | None:
    """--gold/--no-gold as the stored 1/0 flag, absent as no filter."""
    return None if args.is_gold is None else int(args.is_gold)


def register_releases(subparsers: Any) -> None:
    cg.registry_group(
        subparsers,
        "release",
        "data releases of validated products",
        cmd.mutate(
            "create",
            "create a draft data release",
            releases.create_release,
            (
                ca.CODE,
                ca.NAME,
                ca.req("--version-label", "version_label"),
                ca.DESCRIPTION,
                ca.opt("--doi"),
                ca.NOTES,
            ),
        ),
        cmd.show_command("release", releases.get_release),
        cmd.list_command("releases", releases.list_releases),
        cmd.code_mutate(
            "add-item", "add a validated/archived product", releases.add_release_item, _PRODUCT
        ),
        cmd.code_mutate(
            "remove-item",
            "remove a product from a draft release",
            releases.remove_release_item,
            _PRODUCT,
        ),
        cmd.paged_command(
            "items", "list items sorted by product code", releases.list_release_items, (ca.CODE,)
        ),
        cmd.code_mutate(
            "freeze", "freeze a release, locking its item set", releases.freeze_release
        ),
        cmd.mutate_report(
            "publish",
            "publish a frozen release (exit 1 listing embargoed items)",
            releases.publish_release,
            (ca.CODE, ca.opt("--published-on", "published_on")),
            exit_code=cmd.exit_unless("published"),
        ),
        cmd.code_mutate("withdraw", "withdraw a release", releases.withdraw_release, ca.REASON),
        cmd.code_read(
            "manifest", "deterministic checksum manifest", release_manifest.release_manifest
        ),
        cmd.code_read(
            "verify",
            "verify the stored manifest checksum (exit 1 on mismatch)",
            release_manifest.verify_release,
            exit_code=cmd.exit_unless("verified"),
        ),
        cmd.read_command(
            "summary", "release counts and published totals", release_manifest.release_summary
        ),
    )
    cg.registry_group(
        subparsers,
        "classify-project",
        "citizen-science classification projects",
        cmd.mutate(
            "create",
            "create a classification project with declared answer options",
            classification_projects.create_project,
            (
                ca.CODE,
                ca.NAME,
                ca.req("--source-description", "source_description"),
                ca.req("--question"),
                ca.arg("--option", action="append", default=None, dest="options"),
                ca.opt("--release", "release_code"),
                ca.int_arg("--retirement-count", dest="retirement_count", default=5),
                ca.int_arg(
                    "--consensus-threshold-bps",
                    dest="consensus_threshold_bps",
                    default=6667,
                ),
                ca.NOTES,
            ),
        ),
        cmd.show_command("classification project", classification_projects.get_project),
        cmd.list_command(
            "classification projects",
            classification_projects.list_projects,
            extra_args=(ca.opt("--release", "release_code"),),
        ),
        cmd.status_command(
            "classification project",
            CLASSIFICATION_PROJECT_STATUSES,
            classification_projects.set_project_status,
        ),
        cmd.code_mutate(
            "add-option",
            "add an answer option while the project is draft",
            classification_projects.add_project_option,
            ca.req("--option"),
            ca.text_arg("--label"),
        ),
        cmd.code_read(
            "progress",
            "subject and classification progress with exact bps",
            classification_reports.project_progress,
        ),
    )
    cg.registry_group(
        subparsers,
        "subject",
        "classification subjects",
        cmd.mutate(
            "create",
            "create a subject (optionally gold-standard) in a project",
            subjects.create_subject,
            (
                ca.CODE,
                _PROJECT,
                ca.req("--image", "image_reference"),
                ca.opt("--product", "product_code"),
                ca.arg("--gold", action="store_true", dest="is_gold"),
                ca.opt("--gold-answer", "gold_answer"),
                ca.NOTES,
            ),
        ),
        cmd.show_command("subject", subjects.get_subject),
        cmd.list_command(
            "subjects",
            subjects.list_subjects,
            extra_args=(
                _PROJECT_OPT,
                ca.opt("--product", "product_code"),
                ca.arg(
                    "--gold",
                    action=argparse.BooleanOptionalAction,
                    default=None,
                    dest="is_gold",
                ),
            ),
            omit=("is_gold",),
            derived={"is_gold": _gold_filter},
        ),
        cmd.code_read(
            "consensus", "per-option tallies and retirement progress", subjects.subject_consensus
        ),
        cmd.paged_command(
            "expert-queue",
            "subjects retired without consensus, oldest first",
            subjects.expert_queue,
            (_PROJECT_OPT,),
        ),
        cmd.code_mutate(
            "expert-verdict",
            "resolve a retired subject with an expert answer (segregated)",
            subjects.expert_verdict,
            ca.req("--answer"),
        ),
    )
    cg.registry_group(
        subparsers,
        "classification",
        "volunteer classifications and classifier quality",
        cmd.mutate(
            "record",
            "record one classifier's answer to a subject",
            classifications.record_classification,
            (
                ca.req("--subject", "subject_code"),
                ca.req("--classifier", "classifier_id"),
                ca.req("--answer"),
                ca.int_arg("--weight", default=1),
            ),
        ),
        cmd.paged_command(
            "list",
            "list classifications",
            classifications.list_classifications,
            (
                ca.opt("--subject", "subject_code"),
                _PROJECT_OPT,
                ca.opt("--classifier", "classifier_id"),
                ca.opt("--answer", "answer_option"),
            ),
        ),
        cmd.mutate_report(
            "import",
            "bulk-import classifications from CSV/JSON-lines (exit 1 on row failures)",
            classification_import.import_classifications,
            (
                ca.arg("path"),
                ca.choice("--format", INGEST_FORMATS, dest="input_format"),
                ca.arg("--skip-invalid", action="store_true", dest="skip_invalid"),
                ca.arg("--dry-run", action="store_true", dest="dry_run"),
            ),
            exit_code=cmd.exit_if("failed"),
            permission="import",
        ),
        cmd.read_command(
            "stats",
            "one classifier's agreement, gold accuracy, suggested weight",
            classification_reports.classifier_stats,
            (ca.arg("classifier_id"), _PROJECT_OPT),
        ),
        cmd.paged_command(
            "leaderboard",
            "classifiers ranked by votes",
            classification_reports.leaderboard,
            (_PROJECT_OPT,),
        ),
        cmd.paged_command(
            "weight-suggestions",
            "classifiers ranked by gold accuracy with suggested weights",
            classification_reports.weight_suggestions,
            (_PROJECT_OPT,),
        ),
    )
