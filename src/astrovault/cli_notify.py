"""CLI surface for the notification outbox.

``notify dispatch`` renders pending mail for an external mailer;
without ``--mark-sent`` it is a dry run and marks nothing. Dispatch
and suppression are admin-permission commands in strict-actor mode
(the handoff contains recipient addresses); scans take the permission
of the domain they scan.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import (
    notification_dispatch,
    notification_events,
    notification_templates,
    notifications,
)
from astrovault.errors import refuse
from astrovault.store import Store
from astrovault.vocab_coordination import NOTIFICATION_KINDS, NOTIFICATION_STATUSES


def _template_values(args: Any) -> dict[str, str]:
    """Parse repeated --value key=value flags for notify enqueue."""
    values: dict[str, str] = {}
    for item in args.values_list or []:
        key, separator, value = item.partition("=")
        if not separator or not key.strip():
            raise refuse("invalid_template_value", f"--value must be key=value: {item!r}")
        values[key.strip()] = value
    return values


def _templates(store: Store) -> dict[str, object]:
    return notification_templates.template_catalogue()


_ID_FIELDS = {"notification_id": "id"}


def _scan_command(
    name: str, help_text: str, fn: Any, args: tuple[Any, ...], permission: str
) -> Any:
    """One idempotent notification scan, under its domain permission."""
    return cmd.mutate_report(name, help_text, fn, args, permission=permission)


def _id_command(name: str, help_text: str, fn: Any, args: tuple[Any, ...], **kw: Any) -> Any:
    """One notification mutation addressed by numeric id."""
    return cmd.mutate(name, help_text, fn, args, fields=_ID_FIELDS, **kw)


def _admin_command(name: str, help_text: str, fn: Any, args: tuple[Any, ...]) -> Any:
    """One admin-permission suppression mutation addressed by email."""
    return cmd.mutate(name, help_text, fn, args, permission="admin")


def register_notify(subparsers: Any) -> None:
    cg.registry_group(
        subparsers,
        "notify",
        "notification outbox for an external mailer",
        cmd.mutate(
            "enqueue",
            "enqueue a templated notification",
            notifications.enqueue_notification,
            (
                ca.choice("--kind", NOTIFICATION_KINDS, required=True),
                ca.req("--to", "recipient_email"),
                ca.req("--dedupe-key", "dedupe_key"),
                ca.arg(
                    "--value",
                    action="append",
                    default=[],
                    dest="values_list",
                    help="template placeholder key=value (repeatable)",
                ),
            ),
            omit=("values_list",),
            derived={"values": _template_values},
        ),
        cmd.row_command(
            "show",
            "show one notification",
            notifications.get_notification,
            (ca.ID,),
            fields=_ID_FIELDS,
        ),
        cmd.paged_command(
            "list",
            "list notifications",
            notifications.list_notifications,
            (
                ca.choice("--status", NOTIFICATION_STATUSES),
                ca.choice("--kind", NOTIFICATION_KINDS),
                ca.opt("--to", "recipient_email"),
            ),
        ),
        cmd.mutate_report(
            "dispatch",
            "render pending mail for the external mailer " "(dry run unless --mark-sent)",
            notification_dispatch.dispatch_notifications,
            (
                ca.arg("--dry-run", action="store_true", dest="dry_run"),
                ca.arg("--mark-sent", action="store_true", dest="mark_sent"),
                ca.opt("--output", "output_path"),
                ca.int_arg("--limit", default=500),
            ),
            permission="admin",
        ),
        _id_command(
            "fail",
            "record the mailer's failure report for one notification",
            notifications.mark_notification_failed,
            (ca.ID, ca.req("--reason")),
        ),
        _id_command(
            "requeue",
            "return a failed or suppressed notification to pending",
            notifications.requeue_notification,
            (ca.ID,),
        ),
        _admin_command(
            "suppress",
            "suppress an email address",
            notification_dispatch.suppress_email,
            (ca.arg("email"), ca.REASON),
        ),
        _admin_command(
            "unsuppress",
            "remove an email address from suppression",
            notification_dispatch.unsuppress_email,
            (ca.arg("email"),),
        ),
        cmd.paged_command(
            "suppressed",
            "list suppressed email addresses",
            notification_dispatch.list_suppressed,
            (),
        ),
        cmd.read_command(
            "templates", "list notification kinds, placeholders, and templates", _templates
        ),
        _scan_command(
            "scan-overdue",
            "enqueue overdue-invoice notices (idempotent)",
            notification_events.scan_overdue_invoices,
            (ca.opt("--as-of", "as_of"),),
            "billing",
        ),
        _scan_command(
            "scan-run-reminders",
            "enqueue reminders for runs starting soon (idempotent)",
            notification_events.scan_run_reminders,
            (
                ca.opt("--as-of", "as_of"),
                ca.int_arg("--within-hours", dest="within_hours", default=24),
            ),
            "scheduling",
        ),
    )
