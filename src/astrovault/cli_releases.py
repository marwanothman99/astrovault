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
from astrovault import cli_common as cc
from astrovault.declarations_funding_releases import CLASSIFICATION_PROJECT_STATUSES
from astrovault.ingest_common import INGEST_FORMATS

_PROJECT = cc.req("--project", "project_code")
_PROJECT_OPT = cc.opt("--project", "project_code")
_PRODUCT = cc.req("--product", "product_code")


def _gold_filter(args: argparse.Namespace) -> int | None:
    """--gold/--no-gold as the stored 1/0 flag, absent as no filter."""
    return None if args.is_gold is None else int(args.is_gold)


def register_releases(subparsers: Any) -> None:
    cc.registry_group(
        subparsers,
        "release",
        "data releases of validated products",
        cc.mutate(
            "create",
            "create a draft data release",
            releases.create_release,
            (
                cc.CODE,
                cc.NAME,
                cc.req("--version-label", "version_label"),
                cc.DESCRIPTION,
                cc.opt("--doi"),
                cc.NOTES,
            ),
        ),
        cc.show_command("release", releases.get_release),
        cc.list_command("releases", releases.list_releases),
        cc.code_mutate(
            "add-item", "add a validated/archived product", releases.add_release_item, _PRODUCT
        ),
        cc.code_mutate(
            "remove-item",
            "remove a product from a draft release",
            releases.remove_release_item,
            _PRODUCT,
        ),
        cc.paged_command(
            "items", "list items sorted by product code", releases.list_release_items, (cc.CODE,)
        ),
        cc.code_mutate("freeze", "freeze a release, locking its item set", releases.freeze_release),
        cc.mutate_report(
            "publish",
            "publish a frozen release (exit 1 listing embargoed items)",
            releases.publish_release,
            (cc.CODE, cc.opt("--published-on", "published_on")),
            exit_code=cc.exit_unless("published"),
        ),
        cc.code_mutate("withdraw", "withdraw a release", releases.withdraw_release, cc.REASON),
        cc.code_read(
            "manifest", "deterministic checksum manifest", release_manifest.release_manifest
        ),
        cc.code_read(
            "verify",
            "verify the stored manifest checksum (exit 1 on mismatch)",
            release_manifest.verify_release,
            exit_code=cc.exit_unless("verified"),
        ),
        cc.read_command(
            "summary", "release counts and published totals", release_manifest.release_summary
        ),
    )
    cc.registry_group(
        subparsers,
        "classify-project",
        "citizen-science classification projects",
        cc.mutate(
            "create",
            "create a classification project with declared answer options",
            classification_projects.create_project,
            (
                cc.CODE,
                cc.NAME,
                cc.req("--source-description", "source_description"),
                cc.req("--question"),
                cc.arg("--option", action="append", default=None, dest="options"),
                cc.opt("--release", "release_code"),
                cc.int_arg("--retirement-count", dest="retirement_count", default=5),
                cc.int_arg(
                    "--consensus-threshold-bps",
                    dest="consensus_threshold_bps",
                    default=6667,
                ),
                cc.NOTES,
            ),
        ),
        cc.show_command("classification project", classification_projects.get_project),
        cc.list_command(
            "classification projects",
            classification_projects.list_projects,
            extra_args=(cc.opt("--release", "release_code"),),
        ),
        cc.status_command(
            "classification project",
            CLASSIFICATION_PROJECT_STATUSES,
            classification_projects.set_project_status,
        ),
        cc.code_mutate(
            "add-option",
            "add an answer option while the project is draft",
            classification_projects.add_project_option,
            cc.req("--option"),
            cc.text_arg("--label"),
        ),
        cc.code_read(
            "progress",
            "subject and classification progress with exact bps",
            classification_reports.project_progress,
        ),
    )
    cc.registry_group(
        subparsers,
        "subject",
        "classification subjects",
        cc.mutate(
            "create",
            "create a subject (optionally gold-standard) in a project",
            subjects.create_subject,
            (
                cc.CODE,
                _PROJECT,
                cc.req("--image", "image_reference"),
                cc.opt("--product", "product_code"),
                cc.arg("--gold", action="store_true", dest="is_gold"),
                cc.opt("--gold-answer", "gold_answer"),
                cc.NOTES,
            ),
        ),
        cc.show_command("subject", subjects.get_subject),
        cc.list_command(
            "subjects",
            subjects.list_subjects,
            extra_args=(
                _PROJECT_OPT,
                cc.opt("--product", "product_code"),
                cc.arg(
                    "--gold",
                    action=argparse.BooleanOptionalAction,
                    default=None,
                    dest="is_gold",
                ),
            ),
            omit=("is_gold",),
            derived={"is_gold": _gold_filter},
        ),
        cc.code_read(
            "consensus", "per-option tallies and retirement progress", subjects.subject_consensus
        ),
        cc.paged_command(
            "expert-queue",
            "subjects retired without consensus, oldest first",
            subjects.expert_queue,
            (_PROJECT_OPT,),
        ),
        cc.code_mutate(
            "expert-verdict",
            "resolve a retired subject with an expert answer (segregated)",
            subjects.expert_verdict,
            cc.req("--answer"),
        ),
    )
    cc.registry_group(
        subparsers,
        "classification",
        "volunteer classifications and classifier quality",
        cc.mutate(
            "record",
            "record one classifier's answer to a subject",
            classifications.record_classification,
            (
                cc.req("--subject", "subject_code"),
                cc.req("--classifier", "classifier_id"),
                cc.req("--answer"),
                cc.int_arg("--weight", default=1),
            ),
        ),
        cc.paged_command(
            "list",
            "list classifications",
            classifications.list_classifications,
            (
                cc.opt("--subject", "subject_code"),
                _PROJECT_OPT,
                cc.opt("--classifier", "classifier_id"),
                cc.opt("--answer", "answer_option"),
            ),
        ),
        cc.mutate_report(
            "import",
            "bulk-import classifications from CSV/JSON-lines (exit 1 on row failures)",
            classification_import.import_classifications,
            (
                cc.arg("path"),
                cc.choice("--format", INGEST_FORMATS, dest="input_format"),
                cc.arg("--skip-invalid", action="store_true", dest="skip_invalid"),
                cc.arg("--dry-run", action="store_true", dest="dry_run"),
            ),
            exit_code=cc.exit_if("failed"),
            permission="import",
        ),
        cc.read_command(
            "stats",
            "one classifier's agreement, gold accuracy, suggested weight",
            classification_reports.classifier_stats,
            (cc.arg("classifier_id"), _PROJECT_OPT),
        ),
        cc.paged_command(
            "leaderboard",
            "classifiers ranked by votes",
            classification_reports.leaderboard,
            (_PROJECT_OPT,),
        ),
        cc.paged_command(
            "weight-suggestions",
            "classifiers ranked by gold accuracy with suggested weights",
            classification_reports.weight_suggestions,
            (_PROJECT_OPT,),
        ),
    )
