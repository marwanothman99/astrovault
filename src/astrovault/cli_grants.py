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

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import (
    expenditures,
    funding_sources,
    grant_budget,
    grant_portfolio,
    grant_reports,
    grants,
)
from astrovault import vocab_funding_releases as vf

AS_OF = ca.opt("--as-of", "as_of")
GRANT_ARG = ca.req("--grant", "grant_code")
_CATEGORY = ca.choice("--category", vf.BUDGET_CATEGORIES, required=True)


def money_args(flag: str, cents_flag: str) -> tuple[ca.Arg, ca.Arg]:
    """Decimal-text and exact-cents spellings of one money amount."""
    return ca.opt(flag), ca.int_arg(cents_flag, dest=cents_flag[2:].replace("-", "_"))


def register_grants(subparsers: Any) -> None:
    cg.billing_group(
        subparsers,
        "funding",
        "funding sources",
        cmd.mutate(
            "create",
            "create a funding source",
            funding_sources.create_funding_source,
            (
                ca.CODE,
                ca.NAME,
                ca.choice("--kind", vf.FUNDING_SOURCE_KINDS, required=True),
                ca.req("--contact-email", "contact_email"),
                ca.NOTES,
            ),
        ),
        cmd.read_command(
            "summary",
            "every funding source with its grant book",
            funding_sources.funding_summary,
        ),
        *cg.entity_commands(
            cg.Entity(
                "funding source",
                "funding sources",
                funding_sources.get_funding_source,
                funding_sources.list_funding_sources,
                vf.FUNDING_SOURCE_STATUSES,
                funding_sources.set_funding_source_status,
                list_extra=(ca.choice("--kind", vf.FUNDING_SOURCE_KINDS),),
            )
        ),
    )
    cg.billing_group(
        subparsers,
        "grant",
        "grants and category budgets",
        cmd.mutate(
            "create",
            "create a grant (draft) from a funding source",
            grants.create_grant,
            (
                ca.CODE,
                ca.req("--source", "source_code"),
                ca.req("--title"),
                ca.req("--pi", "pi_code"),
                ca.req("--institution", "institution_code"),
                *money_args("--total", "--total-cents"),
                ca.req("--starts-on", "starts_on"),
                ca.req("--ends-on", "ends_on"),
                ca.int_arg("--overhead-bps", dest="overhead_bps", default=0),
                ca.int_arg(
                    "--reporting-cadence-months",
                    dest="reporting_cadence_months",
                    default=12,
                ),
                ca.NOTES,
            ),
            fields={"total_amount": "total", "total_amount_cents": "total_cents"},
        ),
        cmd.row_command("show", "show one grant with budget totals", grants.get_grant, (ca.CODE,)),
        cmd.list_command(
            "grants",
            grants.list_grants,
            extra_args=(
                ca.opt("--source", "source_code"),
                ca.opt("--pi", "pi_code"),
                ca.opt("--institution", "institution_code"),
            ),
        ),
        cmd.mutate(
            "status",
            "change a grant status (completion gated on milestones)",
            grants.set_grant_status,
            (
                ca.CODE,
                ca.arg("status", choices=vf.GRANT_STATUSES),
                ca.text_arg("--override-reason", dest="override_reason"),
            ),
        ),
        cmd.mutate(
            "budget-add",
            "add a category budget line (sum capped at the award total)",
            grant_budget.write_budget_line,
            (ca.CODE, _CATEGORY, *money_args("--allocated", "--allocated-cents"), ca.NOTES),
            fields={"grant_code": "code"},
        ),
        cmd.mutate(
            "budget-adjust",
            "adjust a category budget line (not below counted spending)",
            grant_budget.write_budget_line,
            (ca.CODE, _CATEGORY, *money_args("--allocated", "--allocated-cents")),
            fields={"grant_code": "code"},
            derived={"adjust": lambda _args: True},
        ),
        cmd.paged_command(
            "budget",
            "list a grant's budget lines",
            grant_budget.list_budget_lines,
            (ca.CODE, ca.choice("--category", vf.BUDGET_CATEGORIES)),
            fields={"grant_code": "code"},
        ),
        cmd.read_command(
            "summary",
            "portfolio summary across all grants and sources",
            grant_portfolio.portfolio_summary,
            (AS_OF,),
        ),
        cmd.read_command(
            "burn-rate",
            "burn-rate report per category (exit 1 at over-budget risk)",
            grant_reports.burn_rate_report,
            (ca.CODE, AS_OF),
            exit_code=cmd.exit_if("at_risk"),
        ),
        cmd.read_command(
            "forecast",
            "projected final spend per category (exit 1 on forecast overrun)",
            grant_reports.forecast_report,
            (ca.CODE, AS_OF),
            exit_code=cmd.exit_if("overrun_count"),
        ),
    )
    cg.billing_group(
        subparsers,
        "expenditure",
        "grant expenditures",
        cmd.mutate(
            "create",
            "record an expenditure against a grant category",
            expenditures.create_expenditure,
            (
                ca.CODE,
                GRANT_ARG,
                _CATEGORY,
                *money_args("--amount", "--amount-cents"),
                ca.req("--spent-on", "spent_on"),
                ca.req("--payee"),
                ca.req("--description"),
                ca.text_arg("--period-override-reason", dest="period_override_reason"),
                ca.NOTES,
            ),
        ),
        cmd.show_command("expenditure", expenditures.get_expenditure),
        cmd.list_command(
            "expenditures",
            expenditures.list_expenditures,
            extra_args=(
                ca.opt("--grant", "grant_code"),
                ca.choice("--category", vf.BUDGET_CATEGORIES),
            ),
        ),
        cmd.mutate(
            "approve",
            "approve an expenditure (segregated, category cap enforced)",
            expenditures.approve_expenditure,
            (ca.CODE,),
        ),
        cmd.mutate(
            "reject",
            "reject an expenditure with a reason (segregated)",
            expenditures.reject_expenditure,
            (ca.CODE, ca.req("--reason")),
        ),
        cmd.read_command(
            "summary",
            "spending summary by category and payee for one grant",
            grant_portfolio.expenditure_summary,
            (ca.CODE, ca.int_arg("--payee-limit", dest="payee_limit", default=10)),
            fields={"grant_code": "code"},
        ),
        cmd.report_command(
            "pending",
            "recorded expenditures awaiting decision (exit 1 while stale)",
            grant_portfolio.pending_expenditures,
            (
                AS_OF,
                ca.opt("--grant", "grant_code"),
                ca.int_arg("--older-than-days", dest="older_than_days", default=30),
            ),
            exit_code=cmd.exit_if("stale_count"),
        ),
        cmd.mutate(
            "reimburse",
            "reimburse an approved expenditure",
            expenditures.reimburse_expenditure,
            (ca.CODE,),
        ),
    )
