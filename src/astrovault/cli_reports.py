"""CLI surface for reporting and analytics (declarations only).

Reports are read commands: no actor is required and nothing is audited.
``--json`` emits the structured payload; text mode lays the same payload
out as tables through the shared renderer (kind ``report``).
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import (
    reports_archive,
    reports_billing,
    reports_catalogue,
    reports_observers,
    reports_proposals,
    reports_safety,
    reports_utilisation,
)
from astrovault.reports_common import ReportWindow

_RANGE_ARGS = (
    ca.arg("--from", default=None, dest="from_date", help="inclusive UTC start date YYYY-MM-DD"),
    ca.arg("--to", default=None, dest="to_date", help="inclusive UTC end date YYYY-MM-DD"),
)
_PAGE_ARGS = (ca.int_arg("--limit", default=100), ca.int_arg("--offset", default=0))
_SITE_ARG = ca.site_arg(required=False)
_CYCLE_ARG = ca.opt("--cycle", "cycle_code")
_INSTITUTION_ARG = ca.opt("--institution", "institution_code")
_AS_OF_DATE_ARG = ca.arg(
    "--as-of", default=None, dest="as_of", help="judgement date YYYY-MM-DD (default today)"
)
_WINDOW_ARGS = (*_RANGE_ARGS, *_PAGE_ARGS)
_AS_OF_WINDOW_ARGS = (*_RANGE_ARGS, _AS_OF_DATE_ARG, *_PAGE_ARGS)


_WINDOW_DESTS = ("from_date", "to_date", "limit", "offset")


def _window(args: Any) -> ReportWindow:
    return ReportWindow(args.from_date, args.to_date, args.limit, args.offset)


def _report(name: str, help_text: str, func: Any, args: tuple[ca.Arg, ...]) -> cmd.Command:
    return cmd.read_command(
        name,
        help_text,
        func,
        args,
        omit=_WINDOW_DESTS,
        derived={"window": _window},
    )


def register_reports(subparsers: Any) -> None:
    cg.add_group(
        subparsers,
        "report",
        "reporting and analytics",
        _report(
            "utilisation",
            "allocated vs run minutes per telescope, site, and cycle",
            reports_utilisation.utilisation_report,
            (_SITE_ARG, ca.telescope_arg(required=False), _CYCLE_ARG, *_WINDOW_ARGS),
        ),
        _report(
            "proposals",
            "proposal decisions, demand vs award, and review scores",
            reports_proposals.proposals_report,
            (_CYCLE_ARG, *_WINDOW_ARGS),
        ),
        _report(
            "archive",
            "product holdings, embargo state, and growth by month",
            reports_archive.archive_report,
            (*_AS_OF_WINDOW_ARGS,),
        ),
        _report(
            "billing",
            "invoice, credit, and visitor-program money",
            reports_billing.billing_report,
            (_INSTITUTION_ARG, _SITE_ARG, *_AS_OF_WINDOW_ARGS),
        ),
        _report(
            "safety",
            "incidents, interlocks, maintenance, and condition breaches",
            reports_safety.safety_report,
            (
                _SITE_ARG,
                *_RANGE_ARGS,
                ca.arg(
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
            (_INSTITUTION_ARG, *_RANGE_ARGS, *_PAGE_ARGS),
        ),
        cmd.read_command(
            "catalogue",
            "list the available reports and their filters",
            reports_catalogue.report_catalogue,
        ),
    )
