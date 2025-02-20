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
from astrovault import cli_common as cc
from astrovault.cli_grants import AS_OF, GRANT_ARG, money_args
from astrovault.declarations import AGREEMENT_KINDS, AGREEMENT_STATUSES


def register_agreements(subparsers: Any) -> None:
    cc.billing_group(
        subparsers,
        "agreement",
        "partner agreements and in-kind contributions",
        cc.mutate(
            "create",
            "create a partner agreement (draft)",
            agreements.create_agreement,
            (
                cc.CODE,
                cc.req("--institution", "institution_code"),
                cc.choice("--kind", AGREEMENT_KINDS, required=True),
                cc.req("--starts-on", "starts_on"),
                cc.req("--ends-on", "ends_on"),
                cc.int_arg(
                    "--guaranteed-minutes-per-cycle",
                    dest="guaranteed_minutes_per_cycle",
                    default=0,
                ),
                cc.text_arg("--credit-terms", dest="credit_terms"),
                cc.NOTES,
            ),
        ),
        cc.row_command(
            "show",
            "show one agreement (derived expiry)",
            agreements.get_agreement,
            (cc.CODE, AS_OF),
        ),
        cc.list_command(
            "partner agreements",
            agreements.list_agreements,
            extra_args=(
                cc.opt("--institution", "institution_code"),
                cc.choice("--kind", AGREEMENT_KINDS),
                AS_OF,
            ),
        ),
        cc.status_command("partner agreement", AGREEMENT_STATUSES, agreements.set_agreement_status),
        cc.read_command(
            "summary",
            "all agreements with guarantees, awards, and in-kind totals",
            agreements.agreement_summary,
            (AS_OF,),
        ),
        cc.read_command(
            "compliance",
            "guaranteed vs awarded minutes per cycle (exit 1 on shortfall)",
            agreements.compliance_report,
            (cc.CODE, cc.opt("--cycle", "cycle_code"), AS_OF),
            exit_code=cc.exit_unless("compliant"),
        ),
        cc.read_command(
            "expiring",
            "active agreements ending soon (exit 1 while any in window)",
            agreements.expiring_agreements,
            (AS_OF, cc.int_arg("--within-days", dest="within_days", default=90)),
            exit_code=cc.exit_if("expiring_count"),
        ),
        cc.mutate(
            "inkind-create",
            "pledge an in-kind contribution under an agreement",
            inkind.create_inkind_contribution,
            (
                cc.CODE,
                cc.req("--agreement", "agreement_code"),
                cc.req("--description"),
                *money_args("--valued", "--valued-cents"),
                cc.req("--contributed-on", "contributed_on"),
                cc.NOTES,
            ),
        ),
        cc.row_command(
            "inkind-show",
            "show one in-kind contribution",
            inkind.get_inkind_contribution,
            (cc.CODE,),
        ),
        cc.list_command(
            "in-kind contributions",
            inkind.list_inkind_contributions,
            name="inkind-list",
            extra_args=(cc.opt("--agreement", "agreement_code"),),
        ),
        cc.mutate(
            "inkind-receive",
            "mark a pledged in-kind contribution received",
            inkind.receive_inkind_contribution,
            (cc.CODE,),
        ),
        cc.mutate(
            "inkind-verify",
            "verify a received in-kind contribution (segregated)",
            inkind.verify_inkind_contribution,
            (cc.CODE,),
        ),
    )
    cc.billing_group(
        subparsers,
        "milestone",
        "grant milestones and deliverables",
        cc.mutate(
            "create",
            "create a grant milestone",
            milestones.create_milestone,
            (
                cc.CODE,
                GRANT_ARG,
                cc.req("--title"),
                cc.req("--due-on", "due_on"),
                cc.text_arg("--evidence", dest="evidence_reference"),
                cc.NOTES,
            ),
        ),
        cc.row_command(
            "show",
            "show one milestone (derived overdue)",
            milestones.get_milestone,
            (cc.CODE, AS_OF),
        ),
        cc.list_command(
            "grant milestones",
            milestones.list_milestones,
            extra_args=(
                cc.opt("--grant", "grant_code"),
                AS_OF,
                cc.arg("--overdue-only", action="store_true", dest="overdue_only"),
            ),
        ),
        cc.mutate(
            "submit",
            "submit a milestone with an evidence reference",
            milestones.submit_milestone,
            (cc.CODE, cc.text_arg("--evidence", dest="evidence_reference")),
        ),
        cc.mutate(
            "accept",
            "accept a submitted milestone",
            milestones.accept_milestone,
            (cc.CODE,),
        ),
        cc.mutate(
            "return",
            "return a submitted milestone to pending",
            milestones.return_milestone,
            (cc.CODE,),
        ),
        cc.read_command(
            "summary",
            "milestone counts by status with the next due",
            milestones.milestone_summary,
            (cc.opt("--grant", "grant_code"), AS_OF),
        ),
        cc.report_command(
            "overdue",
            "overdue milestones report (exit 1 while any stand)",
            milestones.overdue_report,
            (AS_OF, cc.opt("--grant", "grant_code")),
            exit_code=cc.exit_if("overdue_count"),
        ),
    )
