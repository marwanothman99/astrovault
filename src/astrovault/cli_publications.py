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
from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import publication_impact as impact
from astrovault import publication_links as links
from astrovault.vocab_publications import (
    CITATION_SOURCES,
    DEFAULT_UNPUBLISHED_MONTHS,
    IMPACT_STATUSES,
    PUBLICATION_KINDS,
    PUBLICATION_STATUSES,
)

_AUTHOR_ID = ca.arg("author_id", type=int)
_KIND = ca.choice("--kind", PUBLICATION_KINDS)
_YEAR = ca.int_arg("--year")
_CORRESPONDING = ca.arg("--corresponding", action="store_true", help="corresponding author")
_LINK_TARGETS = (
    ("proposal", "--proposal", "proposal_code"),
    ("product", "--product", "product_code"),
    ("release", "--release", "release_code"),
    ("grant", "--grant", "grant_code"),
)


def _link_commands() -> tuple[cmd.Command, ...]:
    commands: list[cmd.Command] = []
    for kind, flag, dest in _LINK_TARGETS:
        commands.append(
            cmd.code_mutate(
                f"link-{kind}",
                f"link a publication to a {kind}",
                links.link_publication,
                ca.req(flag, dest),
                fields={"target_code": dest},
                derived={"kind": lambda _args, k=kind: k},
            )
        )
        commands.append(
            cmd.code_mutate(
                f"unlink-{kind}",
                f"unlink a publication from a {kind}",
                links.unlink_publication,
                ca.req(flag, dest),
                fields={"target_code": dest},
                derived={"kind": lambda _args, k=kind: k},
            )
        )
    return tuple(commands)


def register_publications(subparsers: Any) -> None:
    cg.registry_group(
        subparsers,
        "publication",
        "publications, authorship, links, acknowledgements, impact",
        cmd.mutate(
            "create",
            "register a draft publication",
            publications.create_publication,
            (
                ca.CODE,
                ca.req("--title"),
                ca.choice("--kind", PUBLICATION_KINDS, required=True),
                ca.text_arg("--journal"),
                _YEAR,
                ca.opt("--doi"),
                ca.opt("--arxiv-id", "arxiv_id"),
                ca.opt("--drafted-on", "drafted_on"),
                ca.NOTES,
            ),
        ),
        cmd.row_command(
            "show", "show one publication with counts", publications.get_publication, (ca.CODE,)
        ),
        cmd.list_command(
            "publications",
            publications.list_publications,
            extra_args=(
                _KIND,
                _YEAR,
            ),
        ),
        cmd.code_mutate(
            "update",
            "correct bibliographic metadata (empty doi/arxiv/journal clears)",
            publications.update_publication,
            ca.opt("--title"),
            _KIND,
            ca.opt("--journal"),
            _YEAR,
            ca.arg("--clear-year", action="store_true", dest="clear_year"),
            ca.opt("--doi"),
            ca.opt("--arxiv-id", "arxiv_id"),
            ca.opt("--notes"),
        ),
        cmd.mutate(
            "status",
            "move a publication through its editorial lifecycle",
            publications.set_publication_status,
            (
                ca.CODE,
                ca.arg("status", choices=PUBLICATION_STATUSES),
                ca.opt("--on", "on_date"),
                ca.REASON,
            ),
        ),
        cmd.code_mutate(
            "add-author",
            "add an author (investigator or external name)",
            publication_authors.add_author,
            ca.opt("--investigator", "investigator_code"),
            ca.text_arg("--external-name", dest="external_name"),
            ca.int_arg("--order", dest="author_order"),
            _CORRESPONDING,
            ca.opt("--institution", "institution_code"),
            ca.NOTES,
        ),
        cmd.paged_command(
            "authors",
            "list a publication's byline in order",
            publication_authors.list_authors,
            (ca.CODE,),
        ),
        cmd.code_mutate(
            "update-author",
            "change an author's corresponding flag or affiliation",
            publication_authors.update_author,
            _AUTHOR_ID,
            ca.arg(
                "--corresponding",
                action="store_true",
                default=None,
                help="mark corresponding",
            ),
            ca.arg(
                "--no-corresponding",
                action="store_false",
                dest="corresponding",
                help="unmark corresponding",
            ),
            ca.opt("--institution", "institution_code"),
            ca.arg("--clear-institution", action="store_true", dest="clear_institution"),
            ca.opt("--notes"),
        ),
        cmd.code_mutate(
            "remove-author",
            "remove one author by id",
            publication_authors.remove_author,
            _AUTHOR_ID,
        ),
        cmd.mutate_rows(
            "reorder-authors",
            "rewrite the byline order from author ids (3,1,2)",
            publication_authors.reorder_authors,
            (ca.CODE, ca.req("--order")),
        ),
        cmd.code_mutate(
            "record-citations",
            "record a citation snapshot from a named source",
            publication_citations.record_citations,
            ca.int_arg("--count", required=True, dest="citation_count"),
            ca.choice("--source", CITATION_SOURCES, required=True),
            ca.opt("--at", "recorded_at"),
            ca.text_arg("--correction-reason", dest="correction_reason"),
            ca.NOTES,
        ),
        cmd.paged_command(
            "citations",
            "list citation snapshots, newest first",
            publication_citations.list_citation_snapshots,
            (ca.CODE,),
        ),
        *_link_commands(),
        cmd.code_read("links", "list every link of a publication", links.publication_links),
        cmd.read_command(
            "acknowledgement",
            "generate the acknowledgement text (exit 1 while links missing)",
            links.acknowledgement,
            (ca.CODE, ca.opt("--template")),
            exit_code=cmd.exit_unless("ok"),
        ),
        cmd.read_command(
            "impact",
            "impact counts per cycle, institution, and telescope",
            impact.impact_report,
        ),
        cmd.report_command(
            "time-to-publication",
            "whole months from earliest award to publication",
            impact.time_to_publication,
        ),
        cmd.partial_report(
            "unpublished",
            "old awarded allocations with no impact publication (exit 1 while any)",
            impact.unpublished_allocations,
            (
                ca.int_arg(
                    "--older-than-months",
                    dest="older_than_months",
                    default=DEFAULT_UNPUBLISHED_MONTHS,
                ),
                ca.opt("--as-of", "as_of"),
            ),
        ),
    )
    cg.registry_group(
        subparsers,
        "bibliography",
        "BibTeX export and import of accepted/published work",
        cmd.read_command(
            "export",
            "export accepted/published publications as BibTeX",
            bibliography.export_bibliography,
            (
                _KIND,
                _YEAR,
                ca.choice("--status", IMPACT_STATUSES),
            ),
            kind="text",
        ),
        cmd.mutate(
            "import",
            "import a BibTeX file (exit 1 when any entry fails)",
            bibliography.import_bibliography,
            (
                ca.arg("path", help="input file, or - for stdin"),
                ca.arg("--status", choices=PUBLICATION_STATUSES, default="published"),
                ca.arg("--skip-invalid", action="store_true", dest="skip_invalid"),
                ca.arg("--dry-run", action="store_true", dest="dry_run"),
            ),
            kind="report",
            permission="import",
            exit_code=cmd.exit_if("failed"),
        ),
    )
