"""CLI surface for targets and observing runs (declarations only)."""

from __future__ import annotations

from typing import Any

from astrovault import targets
from astrovault.cli_common import (
    Command,
    add_group,
    arg,
    list_command,
    show_command,
    status_command,
)
from astrovault.declarations import TARGET_OBJECT_TYPES, TARGET_STATUSES


def register_observing(subparsers: Any) -> None:
    add_group(
        subparsers,
        "target",
        "observing targets",
        Command(
            "create",
            "register a target",
            targets.create_target,
            args=(
                arg("code"),
                arg("--name", required=True),
                arg(
                    "--object-type", required=True, choices=TARGET_OBJECT_TYPES, dest="object_type"
                ),
                arg("--ra-deg", type=float, default=None, dest="ra_deg"),
                arg("--dec-deg", type=float, default=None, dest="dec_deg"),
                arg(
                    "--ra", default=None, dest="ra_sexagesimal", help="right ascension HH:MM:SS.ss"
                ),
                arg(
                    "--dec", default=None, dest="dec_sexagesimal", help="declination [+-]DD:MM:SS.s"
                ),
                arg("--magnitude", type=float, default=None),
                arg("--catalogue", default=""),
                arg("--notes", default=""),
            ),
        ),
        show_command("target", targets.get_target),
        list_command(
            "targets",
            targets.list_targets,
            extra_args=(
                arg("--object-type", default=None, choices=TARGET_OBJECT_TYPES, dest="object_type"),
            ),
            fields={"object_type": "object_type"},
        ),
        status_command("target", TARGET_STATUSES, targets.set_target_status),
    )
