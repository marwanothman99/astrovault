"""CLI surface for reporting and analytics (declarations only).

Reports are read commands: no actor is required and nothing is audited.
``--json`` emits the structured payload; text mode lays the same payload
out as tables through the shared renderer (kind ``report``).
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_common as cc
from astrovault import (
    reports_archive,
    reports_billing,
    reports_catalogue,
    reports_observers,
    reports_proposals,
    reports_safety,
    reports_utilisation,
)

_RANGE_ARGS = (
    cc.arg("--from", default=None, dest="from_date", help="inclusive UTC start date YYYY-MM-DD"),
    cc.arg("--to", default=None, dest="to_date", help="inclusive UTC end date YYYY-MM-DD"),
)
_PAGE_ARGS = (cc.arg("--limit", type=int, default=100), cc.arg("--offset", type=int, default=0))


def _report(name: str, help_text: str, func: Any, args: tuple[cc.Arg, ...]) -> cc.Command:
    return cc.Command(
        name,
        help_text,
        func,
        args=args,
        mutating=False,
        kind="report",
        permission="read",
    )


def register_reports(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "report",
        "reporting and analytics",
        _report(
            "utilisation",
            "allocated vs run minutes per telescope, site, and cycle",
            reports_utilisation.utilisation_report,
            (
                cc.arg("--site", default=None, dest="site_code"),
                cc.arg("--telescope", default=None, dest="telescope_code"),
                cc.arg("--cycle", default=None, dest="cycle_code"),
                *_RANGE_ARGS,
                *_PAGE_ARGS,
            ),
        ),
        _report(
            "proposals",
            "proposal decisions, demand vs award, and review scores",
            reports_proposals.proposals_report,
            (
                cc.arg("--cycle", default=None, dest="cycle_code"),
                *_RANGE_ARGS,
                *_PAGE_ARGS,
            ),
        ),
        _report(
            "archive",
            "product holdings, embargo state, and growth by month",
            reports_archive.archive_report,
            (
                *_RANGE_ARGS,
                cc.arg(
                    "--as-of",
                    default=None,
                    dest="as_of",
                    help="embargo judgement date YYYY-MM-DD (default today)",
                ),
                *_PAGE_ARGS,
            ),
        ),
        _report(
            "billing",
            "invoice, credit, and visitor-program money",
            reports_billing.billing_report,
            (
                cc.arg("--institution", default=None, dest="institution_code"),
                cc.arg("--site", default=None, dest="site_code"),
                *_RANGE_ARGS,
                cc.arg(
                    "--as-of",
                    default=None,
                    dest="as_of",
                    help="overdue judgement date YYYY-MM-DD (default today)",
                ),
                *_PAGE_ARGS,
            ),
        ),
        _report(
            "safety",
            "incidents, interlocks, maintenance, and condition breaches",
            reports_safety.safety_report,
            (
                cc.arg("--site", default=None, dest="site_code"),
                *_RANGE_ARGS,
                cc.arg(
                    "--as-of",
                    default=None,
                    dest="as_of",
                    help="open-interlock judgement datetime (default now)",
                ),
                *_PAGE_ARGS,
            ),
        ),
        _report(
            "observers",
            "runs, targets, proposals, and reviews per investigator",
            reports_observers.observers_report,
            (
                cc.arg("--institution", default=None, dest="institution_code"),
                *_RANGE_ARGS,
                *_PAGE_ARGS,
            ),
        ),
        cc.Command(
            "catalogue",
            "list the available reports and their filters",
            reports_catalogue.report_catalogue,
            fields={},
            mutating=False,
            kind="report",
            permission="read",
        ),
    )
