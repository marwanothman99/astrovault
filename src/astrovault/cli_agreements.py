"""CLI surface for partner agreements, in-kind, and milestones.

Declarations only; the domain rules live in ``agreements``,
``inkind``, and ``milestones``. Partial answers exit 1 with the full
payload: agreement compliance with a guaranteed-time shortfall, and
the overdue-milestone report while any milestone is overdue. All
mutations declare the ``billing`` permission group, like the grant
commands in ``cli_grants``.
"""

from __future__ import annotations

from typing import Any

from astrovault import agreements, inkind, milestones
from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault.cli_grants import AS_OF, GRANT_ARG, money_args
from astrovault.vocab_funding_releases import AGREEMENT_KINDS, AGREEMENT_STATUSES


def register_agreements(subparsers: Any) -> None:
    cg.billing_group(
        subparsers,
        "agreement",
        "partner agreements and in-kind contributions",
        cmd.mutate(
            "create",
            "create a partner agreement (draft)",
            agreements.create_agreement,
            (
                ca.CODE,
                ca.req("--institution", "institution_code"),
                ca.choice("--kind", AGREEMENT_KINDS, required=True),
                ca.req("--starts-on", "starts_on"),
                ca.req("--ends-on", "ends_on"),
                ca.int_arg(
                    "--guaranteed-minutes-per-cycle",
                    dest="guaranteed_minutes_per_cycle",
                    default=0,
                ),
                ca.text_arg("--credit-terms", dest="credit_terms"),
                ca.NOTES,
            ),
        ),
        cmd.row_command(
            "show",
            "show one agreement (derived expiry)",
            agreements.get_agreement,
            (ca.CODE, AS_OF),
        ),
        cmd.list_command(
            "partner agreements",
            agreements.list_agreements,
            extra_args=(
                ca.opt("--institution", "institution_code"),
                ca.choice("--kind", AGREEMENT_KINDS),
                AS_OF,
            ),
        ),
        cmd.status_command(
            "partner agreement", AGREEMENT_STATUSES, agreements.set_agreement_status
        ),
        cmd.read_command(
            "summary",
            "all agreements with guarantees, awards, and in-kind totals",
            agreements.agreement_summary,
            (AS_OF,),
        ),
        cmd.code_read(
            "compliance",
            "guaranteed vs awarded minutes per cycle (exit 1 on shortfall)",
            agreements.compliance_report,
            ca.opt("--cycle", "cycle_code"),
            AS_OF,
            exit_code=cmd.exit_unless("compliant"),
        ),
        cmd.read_command(
            "expiring",
            "active agreements ending soon (exit 1 while any in window)",
            agreements.expiring_agreements,
            (AS_OF, ca.int_arg("--within-days", dest="within_days", default=90)),
            exit_code=cmd.exit_if("expiring_count"),
        ),
        cmd.mutate(
            "inkind-create",
            "pledge an in-kind contribution under an agreement",
            inkind.create_inkind_contribution,
            (
                ca.CODE,
                ca.req("--agreement", "agreement_code"),
                ca.req("--description"),
                *money_args("--valued", "--valued-cents"),
                ca.req("--contributed-on", "contributed_on"),
                ca.NOTES,
            ),
        ),
        cmd.row_command(
            "inkind-show",
            "show one in-kind contribution",
            inkind.get_inkind_contribution,
            (ca.CODE,),
        ),
        cmd.list_command(
            "in-kind contributions",
            inkind.list_inkind_contributions,
            name="inkind-list",
            extra_args=(ca.opt("--agreement", "agreement_code"),),
        ),
        cmd.code_mutate(
            "inkind-receive",
            "mark a pledged contribution received",
            inkind.receive_inkind_contribution,
        ),
        cmd.code_mutate(
            "inkind-verify",
            "verify a received contribution (segregated)",
            inkind.verify_inkind_contribution,
        ),
    )
    cg.billing_group(
        subparsers,
        "milestone",
        "grant milestones and deliverables",
        cmd.mutate(
            "create",
            "create a grant milestone",
            milestones.create_milestone,
            (
                ca.CODE,
                GRANT_ARG,
                ca.req("--title"),
                ca.req("--due-on", "due_on"),
                ca.text_arg("--evidence", dest="evidence_reference"),
                ca.NOTES,
            ),
        ),
        cmd.row_command(
            "show",
            "show one milestone (derived overdue)",
            milestones.get_milestone,
            (ca.CODE, AS_OF),
        ),
        cmd.list_command(
            "grant milestones",
            milestones.list_milestones,
            extra_args=(
                ca.opt("--grant", "grant_code"),
                AS_OF,
                ca.arg("--overdue-only", action="store_true", dest="overdue_only"),
            ),
        ),
        cmd.code_mutate(
            "submit",
            "submit a milestone with an evidence reference",
            milestones.submit_milestone,
            ca.text_arg("--evidence", dest="evidence_reference"),
        ),
        cmd.code_mutate("accept", "accept a submitted milestone", milestones.accept_milestone),
        cmd.code_mutate(
            "return", "return a submitted milestone to pending", milestones.return_milestone
        ),
        cmd.read_command(
            "summary",
            "milestone counts by status with the next due",
            milestones.milestone_summary,
            (ca.opt("--grant", "grant_code"), AS_OF),
        ),
        cmd.report_command(
            "overdue",
            "overdue milestones report (exit 1 while any stand)",
            milestones.overdue_report,
            (AS_OF, ca.opt("--grant", "grant_code")),
            exit_code=cmd.exit_if("overdue_count"),
        ),
    )
