"""CLI surface for handovers and the night log (declarations only).

``handover`` carries items from outgoing to incoming staff and refuses
to close over unacknowledged critical items. ``nightlog`` is append-only:
add, show, and list are the whole surface — deliberately no update or
delete command, matching the domain module and the database triggers.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_common as cc
from astrovault import handover_items, handovers, nightlog
from astrovault.declarations import HANDOVER_SEVERITIES, NIGHT_LOG_CATEGORIES


def register_handover(subparsers: Any) -> None:
    _handovers(subparsers)
    _nightlog(subparsers)


def _handovers(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "handover",
        "shift handovers and their items",
        cc.Command(
            "create",
            "open a handover from outgoing to incoming staff",
            handovers.create_handover,
            args=(
                cc.CODE,
                cc.site_arg(),
                cc.req("--outgoing", "outgoing_staff_code"),
                cc.req("--incoming", "incoming_staff_code"),
                cc.req("--summary"),
                cc.opt("--outgoing-shift", "outgoing_shift_code"),
                cc.opt("--incoming-shift", "incoming_shift_code"),
            ),
        ),
        cc.show_command("handover", handovers.get_handover),
        cc.list_command(
            "handovers",
            handovers.list_handovers,
            extra_args=(
                cc.site_arg(required=False),
                cc.opt("--outgoing", "outgoing_staff_code"),
                cc.opt("--incoming", "incoming_staff_code"),
            ),
        ),
        cc.read_command(
            "digest",
            "open handovers per site (exit 1 over unacknowledged critical items)",
            handovers.open_handover_digest,
            args=(cc.site_arg(required=False),),
            exit_code=cc.exit_if("unacknowledged_critical"),
        ),
        cc.Command(
            "add-item",
            "add an open item to a handover",
            handover_items.add_handover_item,
            args=(
                cc.CODE,
                cc.req("--text"),
                cc.arg("--severity", default="minor", choices=HANDOVER_SEVERITIES),
                cc.opt("--incident", "incident_code"),
            ),
            fields={
                "handover_code": "code",
                "text": "text",
                "severity": "severity",
                "incident_code": "incident_code",
            },
        ),
        cc.paged_command(
            "items",
            "list a handover's items",
            handover_items.list_handover_items,
            args=(cc.CODE,),
            fields={"handover_code": "code"},
        ),
        cc.Command(
            "acknowledge",
            "incoming staff acknowledges a handover item",
            handover_items.acknowledge_handover_item,
            args=(cc.arg("item_id", type=int), cc.req("--by", "acknowledged_by")),
        ),
        cc.Command(
            "resolve",
            "resolve a handover item (critical must be acknowledged first)",
            handover_items.resolve_handover_item,
            args=(cc.arg("item_id", type=int),),
        ),
        cc.Command(
            "close",
            "close a handover (refused over unacknowledged critical items)",
            handovers.close_handover,
            args=(cc.CODE,),
        ),
        permission="scheduling",
    )


def _nightlog(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "nightlog",
        "append-only night log",
        cc.Command(
            "add",
            "append a night log entry (immutable once written)",
            nightlog.add_entry,
            args=(
                cc.site_arg(),
                cc.req("--author", "author_staff_code"),
                cc.choice("--category", NIGHT_LOG_CATEGORIES, required=True),
                cc.req("--text"),
                cc.opt("--date", "log_date"),
                cc.int_arg("--corrects", dest="corrects_entry_id"),
            ),
        ),
        cc.read_command(
            "show",
            "show one night log entry",
            nightlog.get_entry,
            args=(cc.arg("entry_id", type=int),),
            kind="row",
        ),
        cc.paged_command(
            "list",
            "list night log entries in log order",
            nightlog.list_entries,
            args=(
                cc.site_arg(required=False),
                cc.opt("--date", "log_date"),
                cc.opt("--author", "author_staff_code"),
                cc.choice("--category", NIGHT_LOG_CATEGORIES),
                cc.opt("--from", "from_date"),
                cc.opt("--to", "to_date"),
                cc.opt("--text-query", "text_query"),
            ),
        ),
        permission="scheduling",
    )
