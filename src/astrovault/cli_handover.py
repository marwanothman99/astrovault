"""CLI surface for handovers and the night log (declarations only).

``handover`` carries items from outgoing to incoming staff and refuses
to close over unacknowledged critical items. ``nightlog`` is append-only:
add, show, and list are the whole surface — deliberately no update or
delete command, matching the domain module and the database triggers.
"""

from __future__ import annotations

from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import handover_items, handovers, nightlog
from astrovault.vocab_coordination import HANDOVER_SEVERITIES, NIGHT_LOG_CATEGORIES


def register_handover(subparsers: Any) -> None:
    _handovers(subparsers)
    _nightlog(subparsers)


def _handovers(subparsers: Any) -> None:
    cg.scheduling_group(
        subparsers,
        "handover",
        "shift handovers and their items",
        cmd.mutate(
            "create",
            "open a handover from outgoing to incoming staff",
            handovers.create_handover,
            (
                ca.CODE,
                ca.site_arg(),
                ca.req("--outgoing", "outgoing_staff_code"),
                ca.req("--incoming", "incoming_staff_code"),
                ca.req("--summary"),
                ca.opt("--outgoing-shift", "outgoing_shift_code"),
                ca.opt("--incoming-shift", "incoming_shift_code"),
            ),
        ),
        cmd.show_command("handover", handovers.get_handover),
        cmd.list_command(
            "handovers",
            handovers.list_handovers,
            extra_args=(
                ca.site_arg(required=False),
                ca.opt("--outgoing", "outgoing_staff_code"),
                ca.opt("--incoming", "incoming_staff_code"),
            ),
        ),
        cmd.read_command(
            "digest",
            "open handovers per site (exit 1 over unacknowledged critical items)",
            handovers.open_handover_digest,
            (ca.site_arg(required=False),),
            exit_code=cmd.exit_if("unacknowledged_critical"),
        ),
        cmd.mutate(
            "add-item",
            "add an open item to a handover",
            handover_items.add_handover_item,
            (
                ca.CODE,
                ca.req("--text"),
                ca.arg("--severity", default="minor", choices=HANDOVER_SEVERITIES),
                ca.opt("--incident", "incident_code"),
            ),
            fields={"handover_code": "code"},
        ),
        cmd.paged_command(
            "items",
            "list a handover's items",
            handover_items.list_handover_items,
            (ca.CODE,),
            fields={"handover_code": "code"},
        ),
        cmd.mutate(
            "acknowledge",
            "incoming staff acknowledges a handover item",
            handover_items.acknowledge_handover_item,
            (ca.arg("item_id", type=int), ca.req("--by", "acknowledged_by")),
        ),
        cmd.mutate(
            "resolve",
            "resolve a handover item (critical must be acknowledged first)",
            handover_items.resolve_handover_item,
            (ca.arg("item_id", type=int),),
        ),
        cmd.mutate(
            "close",
            "close a handover (refused over unacknowledged critical items)",
            handovers.close_handover,
            (ca.CODE,),
        ),
    )


def _nightlog(subparsers: Any) -> None:
    cg.scheduling_group(
        subparsers,
        "nightlog",
        "append-only night log",
        cmd.mutate(
            "add",
            "append a night log entry (immutable once written)",
            nightlog.add_entry,
            (
                ca.site_arg(),
                ca.req("--author", "author_staff_code"),
                ca.choice("--category", NIGHT_LOG_CATEGORIES, required=True),
                ca.req("--text"),
                ca.opt("--date", "log_date"),
                ca.int_arg("--corrects", dest="corrects_entry_id"),
            ),
        ),
        cmd.row_command(
            "show",
            "show one night log entry",
            nightlog.get_entry,
            (ca.arg("entry_id", type=int),),
        ),
        cmd.paged_command(
            "list",
            "list night log entries in log order",
            nightlog.list_entries,
            (
                ca.site_arg(required=False),
                ca.opt("--date", "log_date"),
                ca.opt("--author", "author_staff_code"),
                ca.choice("--category", NIGHT_LOG_CATEGORIES),
                ca.opt("--from", "from_date"),
                ca.opt("--to", "to_date"),
                ca.opt("--text-query", "text_query"),
            ),
        ),
    )
