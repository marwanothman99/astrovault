"""CLI surface for publications and bibliography.

Declarations only; domain rules live in ``publications``,
``publication_authors``, ``publication_citations``,
``publication_links``, ``publication_impact``, and ``bibliography``.
Partial answers: ``publication acknowledgement`` exits 1 while links
are missing, ``publication unpublished`` exits 1 while old
allocations stand without an impact publication, and
``bibliography import`` exits 1 when any entry fails. Publication
mutations declare ``registry-write``; bibliography import declares
``import``, like the bundle import it mirrors.
"""

from __future__ import annotations

from typing import Any

from astrovault import bibliography, publication_authors, publication_citations, publications
from astrovault import cli_common as cc
from astrovault import publication_impact as impact
from astrovault import publication_links as links
from astrovault.vocab_publications import (
    CITATION_SOURCES,
    DEFAULT_UNPUBLISHED_MONTHS,
    IMPACT_STATUSES,
    PUBLICATION_KINDS,
    PUBLICATION_STATUSES,
)

_AUTHOR_ID = cc.arg("author_id", type=int)
_CORRESPONDING = cc.arg("--corresponding", action="store_true", help="corresponding author")
_LINK_TARGETS = (
    ("proposal", "--proposal", "proposal_code"),
    ("product", "--product", "product_code"),
    ("release", "--release", "release_code"),
    ("grant", "--grant", "grant_code"),
)


def _link_commands() -> tuple[cc.Command, ...]:
    commands: list[cc.Command] = []
    for kind, flag, dest in _LINK_TARGETS:
        commands.append(
            cc.code_mutate(
                f"link-{kind}",
                f"link a publication to a {kind}",
                links.link_publication,
                cc.req(flag, dest),
                fields={"target_code": dest},
                derived={"kind": lambda _args, k=kind: k},
            )
        )
        commands.append(
            cc.code_mutate(
                f"unlink-{kind}",
                f"unlink a publication from a {kind}",
                links.unlink_publication,
                cc.req(flag, dest),
                fields={"target_code": dest},
                derived={"kind": lambda _args, k=kind: k},
            )
        )
    return tuple(commands)


def register_publications(subparsers: Any) -> None:
    cc.registry_group(
        subparsers,
        "publication",
        "publications, authorship, links, acknowledgements, impact",
        cc.mutate(
            "create",
            "register a draft publication",
            publications.create_publication,
            (
                cc.CODE,
                cc.req("--title"),
                cc.choice("--kind", PUBLICATION_KINDS, required=True),
                cc.text_arg("--journal"),
                cc.int_arg("--year"),
                cc.opt("--doi"),
                cc.opt("--arxiv-id", "arxiv_id"),
                cc.opt("--drafted-on", "drafted_on"),
                cc.NOTES,
            ),
        ),
        cc.row_command(
            "show", "show one publication with counts", publications.get_publication, (cc.CODE,)
        ),
        cc.list_command(
            "publications",
            publications.list_publications,
            extra_args=(
                cc.choice("--kind", PUBLICATION_KINDS),
                cc.int_arg("--year"),
            ),
        ),
        cc.code_mutate(
            "update",
            "correct bibliographic metadata (empty doi/arxiv/journal clears)",
            publications.update_publication,
            cc.opt("--title"),
            cc.choice("--kind", PUBLICATION_KINDS),
            cc.opt("--journal"),
            cc.int_arg("--year"),
            cc.arg("--clear-year", action="store_true", dest="clear_year"),
            cc.opt("--doi"),
            cc.opt("--arxiv-id", "arxiv_id"),
            cc.opt("--notes"),
        ),
        cc.mutate(
            "status",
            "move a publication through its editorial lifecycle",
            publications.set_publication_status,
            (
                cc.CODE,
                cc.arg("status", choices=PUBLICATION_STATUSES),
                cc.opt("--on", "on_date"),
                cc.REASON,
            ),
        ),
        cc.code_mutate(
            "add-author",
            "add an author (investigator or external name)",
            publication_authors.add_author,
            cc.opt("--investigator", "investigator_code"),
            cc.text_arg("--external-name", dest="external_name"),
            cc.int_arg("--order", dest="author_order"),
            _CORRESPONDING,
            cc.opt("--institution", "institution_code"),
            cc.NOTES,
        ),
        cc.paged_command(
            "authors",
            "list a publication's byline in order",
            publication_authors.list_authors,
            (cc.CODE,),
        ),
        cc.code_mutate(
            "update-author",
            "change an author's corresponding flag or affiliation",
            publication_authors.update_author,
            _AUTHOR_ID,
            cc.arg(
                "--corresponding",
                action="store_true",
                default=None,
                help="mark corresponding",
            ),
            cc.arg(
                "--no-corresponding",
                action="store_false",
                dest="corresponding",
                help="unmark corresponding",
            ),
            cc.opt("--institution", "institution_code"),
            cc.arg("--clear-institution", action="store_true", dest="clear_institution"),
            cc.opt("--notes"),
        ),
        cc.code_mutate(
            "remove-author",
            "remove one author by id",
            publication_authors.remove_author,
            _AUTHOR_ID,
        ),
        cc.mutate_rows(
            "reorder-authors",
            "rewrite the byline order from author ids (3,1,2)",
            publication_authors.reorder_authors,
            (cc.CODE, cc.req("--order")),
        ),
        cc.code_mutate(
            "record-citations",
            "record a citation snapshot from a named source",
            publication_citations.record_citations,
            cc.int_arg("--count", required=True, dest="citation_count"),
            cc.choice("--source", CITATION_SOURCES, required=True),
            cc.opt("--at", "recorded_at"),
            cc.text_arg("--correction-reason", dest="correction_reason"),
            cc.NOTES,
        ),
        cc.paged_command(
            "citations",
            "list citation snapshots, newest first",
            publication_citations.list_citation_snapshots,
            (cc.CODE,),
        ),
        *_link_commands(),
        cc.code_read("links", "list every link of a publication", links.publication_links),
        cc.read_command(
            "acknowledgement",
            "generate the acknowledgement text (exit 1 while links missing)",
            links.acknowledgement,
            (cc.CODE, cc.opt("--template")),
            exit_code=cc.exit_unless("ok"),
        ),
        cc.read_command(
            "impact",
            "impact counts per cycle, institution, and telescope",
            impact.impact_report,
        ),
        cc.report_command(
            "time-to-publication",
            "whole months from earliest award to publication",
            impact.time_to_publication,
        ),
        cc.partial_report(
            "unpublished",
            "old awarded allocations with no impact publication (exit 1 while any)",
            impact.unpublished_allocations,
            (
                cc.int_arg(
                    "--older-than-months",
                    dest="older_than_months",
                    default=DEFAULT_UNPUBLISHED_MONTHS,
                ),
                cc.opt("--as-of", "as_of"),
            ),
        ),
    )
    cc.registry_group(
        subparsers,
        "bibliography",
        "BibTeX export and import of accepted/published work",
        cc.read_command(
            "export",
            "export accepted/published publications as BibTeX",
            bibliography.export_bibliography,
            (
                cc.choice("--kind", PUBLICATION_KINDS),
                cc.int_arg("--year"),
                cc.choice("--status", IMPACT_STATUSES),
            ),
            kind="text",
        ),
        cc.mutate(
            "import",
            "import a BibTeX file (exit 1 when any entry fails)",
            bibliography.import_bibliography,
            (
                cc.arg("path", help="input file, or - for stdin"),
                cc.arg("--status", choices=PUBLICATION_STATUSES, default="published"),
                cc.arg("--skip-invalid", action="store_true", dest="skip_invalid"),
                cc.arg("--dry-run", action="store_true", dest="dry_run"),
            ),
            kind="report",
            permission="import",
            exit_code=cc.exit_if("failed"),
        ),
    )
