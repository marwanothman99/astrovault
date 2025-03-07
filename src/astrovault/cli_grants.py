"""CLI surface for funding sources, grants, budgets, and expenditures.

Declarations only; the domain rules live in ``funding_sources``,
``grants``, ``grant_budget``, ``expenditures``, and
``grant_reports`` (agreements and milestones are in
``cli_agreements``). Money enters as decimal text
(``--total 12000.00``) or exact integer cents
(``--total-cents 1200000``), never both. The burn-rate report is a
partial answer: exit 1 at over-budget risk, payload in full. All
mutations declare the ``billing`` permission group, so strict mode
limits grant money to billing and admin actors.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_common as cc
from astrovault import (
    expenditures,
    funding_sources,
    grant_budget,
    grant_portfolio,
    grant_reports,
    grants,
)
from astrovault.declarations_funding_releases import (
    BUDGET_CATEGORIES,
    FUNDING_SOURCE_KINDS,
    FUNDING_SOURCE_STATUSES,
    GRANT_STATUSES,
)

AS_OF = cc.opt("--as-of", "as_of")
GRANT_ARG = cc.req("--grant", "grant_code")
_CATEGORY = cc.choice("--category", BUDGET_CATEGORIES, required=True)


def money_args(flag: str, cents_flag: str) -> tuple[cc.Arg, cc.Arg]:
    """Decimal-text and exact-cents spellings of one money amount."""
    return cc.opt(flag), cc.int_arg(cents_flag, dest=cents_flag[2:].replace("-", "_"))


def register_grants(subparsers: Any) -> None:
    cc.billing_group(
        subparsers,
        "funding",
        "funding sources",
        cc.mutate(
            "create",
            "create a funding source",
            funding_sources.create_funding_source,
            (
                cc.CODE,
                cc.NAME,
                cc.choice("--kind", FUNDING_SOURCE_KINDS, required=True),
                cc.req("--contact-email", "contact_email"),
                cc.NOTES,
            ),
        ),
        cc.read_command(
            "summary",
            "every funding source with its grant book",
            funding_sources.funding_summary,
        ),
        *cc.entity_commands(
            "funding source",
            "funding sources",
            funding_sources.get_funding_source,
            funding_sources.list_funding_sources,
            FUNDING_SOURCE_STATUSES,
            funding_sources.set_funding_source_status,
            list_extra=(cc.choice("--kind", FUNDING_SOURCE_KINDS),),
        ),
    )
    cc.billing_group(
        subparsers,
        "grant",
        "grants and category budgets",
        cc.mutate(
            "create",
            "create a grant (draft) from a funding source",
            grants.create_grant,
            (
                cc.CODE,
                cc.req("--source", "source_code"),
                cc.req("--title"),
                cc.req("--pi", "pi_code"),
                cc.req("--institution", "institution_code"),
                *money_args("--total", "--total-cents"),
                cc.req("--starts-on", "starts_on"),
                cc.req("--ends-on", "ends_on"),
                cc.int_arg("--overhead-bps", dest="overhead_bps", default=0),
                cc.int_arg(
                    "--reporting-cadence-months",
                    dest="reporting_cadence_months",
                    default=12,
                ),
                cc.NOTES,
            ),
            fields={"total_amount": "total", "total_amount_cents": "total_cents"},
        ),
        cc.row_command("show", "show one grant with budget totals", grants.get_grant, (cc.CODE,)),
        cc.list_command(
            "grants",
            grants.list_grants,
            extra_args=(
                cc.opt("--source", "source_code"),
                cc.opt("--pi", "pi_code"),
                cc.opt("--institution", "institution_code"),
            ),
        ),
        cc.mutate(
            "status",
            "change a grant status (completion gated on milestones)",
            grants.set_grant_status,
            (
                cc.CODE,
                cc.arg("status", choices=GRANT_STATUSES),
                cc.text_arg("--override-reason", dest="override_reason"),
            ),
        ),
        cc.mutate(
            "budget-add",
            "add a category budget line (sum capped at the award total)",
            grant_budget.write_budget_line,
            (cc.CODE, _CATEGORY, *money_args("--allocated", "--allocated-cents"), cc.NOTES),
            fields={"grant_code": "code"},
        ),
        cc.mutate(
            "budget-adjust",
            "adjust a category budget line (not below counted spending)",
            grant_budget.write_budget_line,
            (cc.CODE, _CATEGORY, *money_args("--allocated", "--allocated-cents")),
            fields={"grant_code": "code"},
            derived={"adjust": lambda _args: True},
        ),
        cc.paged_command(
            "budget",
            "list a grant's budget lines",
            grant_budget.list_budget_lines,
            (cc.CODE, cc.choice("--category", BUDGET_CATEGORIES)),
            fields={"grant_code": "code"},
        ),
        cc.read_command(
            "summary",
            "portfolio summary across all grants and sources",
            grant_portfolio.portfolio_summary,
            (AS_OF,),
        ),
        cc.read_command(
            "burn-rate",
            "burn-rate report per category (exit 1 at over-budget risk)",
            grant_reports.burn_rate_report,
            (cc.CODE, AS_OF),
            exit_code=cc.exit_if("at_risk"),
        ),
        cc.read_command(
            "forecast",
            "projected final spend per category (exit 1 on forecast overrun)",
            grant_reports.forecast_report,
            (cc.CODE, AS_OF),
            exit_code=cc.exit_if("overrun_count"),
        ),
    )
    cc.billing_group(
        subparsers,
        "expenditure",
        "grant expenditures",
        cc.mutate(
            "create",
            "record an expenditure against a grant category",
            expenditures.create_expenditure,
            (
                cc.CODE,
                GRANT_ARG,
                _CATEGORY,
                *money_args("--amount", "--amount-cents"),
                cc.req("--spent-on", "spent_on"),
                cc.req("--payee"),
                cc.req("--description"),
                cc.text_arg("--period-override-reason", dest="period_override_reason"),
                cc.NOTES,
            ),
        ),
        cc.show_command("expenditure", expenditures.get_expenditure),
        cc.list_command(
            "expenditures",
            expenditures.list_expenditures,
            extra_args=(
                cc.opt("--grant", "grant_code"),
                cc.choice("--category", BUDGET_CATEGORIES),
            ),
        ),
        cc.mutate(
            "approve",
            "approve an expenditure (segregated, category cap enforced)",
            expenditures.approve_expenditure,
            (cc.CODE,),
        ),
        cc.mutate(
            "reject",
            "reject an expenditure with a reason (segregated)",
            expenditures.reject_expenditure,
            (cc.CODE, cc.req("--reason")),
        ),
        cc.read_command(
            "summary",
            "spending summary by category and payee for one grant",
            grant_portfolio.expenditure_summary,
            (cc.CODE, cc.int_arg("--payee-limit", dest="payee_limit", default=10)),
            fields={"grant_code": "code"},
        ),
        cc.report_command(
            "pending",
            "recorded expenditures awaiting decision (exit 1 while stale)",
            grant_portfolio.pending_expenditures,
            (
                AS_OF,
                cc.opt("--grant", "grant_code"),
                cc.int_arg("--older-than-days", dest="older_than_days", default=30),
            ),
            exit_code=cc.exit_if("stale_count"),
        ),
        cc.mutate(
            "reimburse",
            "reimburse an approved expenditure",
            expenditures.reimburse_expenditure,
            (cc.CODE,),
        ),
    )
