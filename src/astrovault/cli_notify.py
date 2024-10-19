"""CLI surface for the notification outbox.

``notify dispatch`` renders pending mail for an external mailer;
without ``--mark-sent`` it is a dry run and marks nothing. Dispatch
and suppression are admin-permission commands in strict-actor mode
(the handoff contains recipient addresses); scans take the permission
of the domain they scan.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_common as cc
from astrovault import (
    notification_dispatch,
    notification_events,
    notification_templates,
    notifications,
)
from astrovault.declarations import NOTIFICATION_KINDS, NOTIFICATION_STATUSES
from astrovault.errors import ValidationError
from astrovault.store import Store


def _template_values(args: Any) -> dict[str, str]:
    """Parse repeated --value key=value flags for notify enqueue."""
    values: dict[str, str] = {}
    for item in args.values_list or []:
        key, separator, value = item.partition("=")
        if not separator or not key.strip():
            raise ValidationError(
                f"--value must be key=value: {item!r}", code="invalid_template_value"
            )
        values[key.strip()] = value
    return values


def _templates(store: Store) -> dict[str, object]:
    return notification_templates.template_catalogue()


_ID_FIELDS = {"notification_id": "id"}


def _scan_command(
    name: str, help_text: str, fn: Any, args: tuple[Any, ...], permission: str
) -> Any:
    """One idempotent notification scan, under its domain permission."""
    return cc.mutate(name, help_text, fn, args, kind="report", permission=permission)


def _id_command(name: str, help_text: str, fn: Any, args: tuple[Any, ...], **kw: Any) -> Any:
    """One notification mutation addressed by numeric id."""
    return cc.mutate(name, help_text, fn, args, fields=_ID_FIELDS, **kw)


def _admin_command(name: str, help_text: str, fn: Any, args: tuple[Any, ...]) -> Any:
    """One admin-permission suppression mutation addressed by email."""
    return cc.mutate(name, help_text, fn, args, permission="admin")


def register_notify(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "notify",
        "notification outbox for an external mailer",
        cc.mutate(
            "enqueue",
            "enqueue a templated notification",
            notifications.enqueue_notification,
            (
                cc.choice("--kind", NOTIFICATION_KINDS, required=True),
                cc.req("--to", "recipient_email"),
                cc.req("--dedupe-key", "dedupe_key"),
                cc.arg(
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
        cc.read_command(
            "show",
            "show one notification",
            notifications.get_notification,
            (cc.ID,),
            fields=_ID_FIELDS,
            kind="row",
        ),
        cc.paged_command(
            "list",
            "list notifications",
            notifications.list_notifications,
            (
                cc.choice("--status", NOTIFICATION_STATUSES),
                cc.choice("--kind", NOTIFICATION_KINDS),
                cc.opt("--to", "recipient_email"),
            ),
        ),
        cc.mutate(
            "dispatch",
            "render pending mail for the external mailer " "(dry run unless --mark-sent)",
            notification_dispatch.dispatch_notifications,
            (
                cc.arg("--dry-run", action="store_true", dest="dry_run"),
                cc.arg("--mark-sent", action="store_true", dest="mark_sent"),
                cc.opt("--output", "output_path"),
                cc.int_arg("--limit", default=500),
            ),
            kind="report",
            permission="admin",
        ),
        _id_command(
            "fail",
            "record the mailer's failure report for one notification",
            notifications.mark_notification_failed,
            (cc.ID, cc.req("--reason")),
        ),
        _id_command(
            "requeue",
            "return a failed or suppressed notification to pending",
            notifications.requeue_notification,
            (cc.ID,),
        ),
        _admin_command(
            "suppress",
            "suppress an email address",
            notification_dispatch.suppress_email,
            (cc.arg("email"), cc.REASON),
        ),
        _admin_command(
            "unsuppress",
            "remove an email address from suppression",
            notification_dispatch.unsuppress_email,
            (cc.arg("email"),),
        ),
        cc.paged_command(
            "suppressed",
            "list suppressed email addresses",
            notification_dispatch.list_suppressed,
            (),
        ),
        cc.read_command(
            "templates", "list notification kinds, placeholders, and templates", _templates
        ),
        _scan_command(
            "scan-overdue",
            "enqueue overdue-invoice notices (idempotent)",
            notification_events.scan_overdue_invoices,
            (cc.opt("--as-of", "as_of"),),
            "billing",
        ),
        _scan_command(
            "scan-run-reminders",
            "enqueue reminders for runs starting soon (idempotent)",
            notification_events.scan_run_reminders,
            (
                cc.opt("--as-of", "as_of"),
                cc.int_arg("--within-hours", dest="within_hours", default=24),
            ),
            "scheduling",
        ),
        permission="registry-write",
    )
