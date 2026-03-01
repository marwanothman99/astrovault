"""CLI declarations for the ``lamp`` group: arc lamps and lines.

Declarations only; domain rules live in ``arc_lamps`` and
``lamp_lines``. Lamp registry work needs ``registry-write``;
usage logging is observing work and needs ``scheduling``.
"""

from __future__ import annotations

from typing import Any

from astrovault import arc_lamps, lamp_lines
from astrovault import cli_common as cc
from astrovault import cli_spectroscopy_args as sa
from astrovault import vocab_spectroscopy as vs
from astrovault.store import Store


def _catalogue(store: Store, lamp_type: str | None = None) -> dict[str, object]:
    """Declared reference catalogue; the store is unused by design."""
    del store
    return lamp_lines.reference_catalogue(lamp_type)


def lamp_group(subparsers: Any) -> None:
    """Lamp registry, usage log, and the line catalogue."""
    cc.registry_group(
        subparsers,
        "lamp",
        "arc calibration lamps and the lamp-line catalogue",
        cc.mutate(
            "create",
            "register an arc lamp on a spectrograph",
            arc_lamps.create_lamp,
            (
                cc.CODE,
                cc.instrument_arg(),
                sa.TYPE_REQ,
                cc.int_arg("--lifetime-hours", dest="lifetime_hours", required=True),
                cc.arg("--status", choices=vs.LAMP_STATUSES, default="spare"),
                cc.opt("--installed-on", "installed_on"),
                cc.int_arg("--used-minutes", dest="used_minutes", default=0),
                cc.NOTES,
            ),
        ),
        *cc.entity_commands(
            cc.Entity(
                "arc lamp",
                "arc lamps",
                arc_lamps.get_lamp,
                arc_lamps.list_lamps,
                vs.LAMP_STATUSES,
                arc_lamps.set_lamp_status,
                list_extra=(cc.instrument_arg(required=False), sa.TYPE_ARG),
            )
        ),
        cc.code_mutate(
            "update",
            "correct lifetime rating, installation date, or notes",
            arc_lamps.update_lamp,
            cc.int_arg("--lifetime-hours", dest="lifetime_hours"),
            cc.opt("--installed-on", "installed_on"),
            cc.NOTES,
        ),
        cc.code_mutate(
            "usage-record",
            "log arc minutes against an installed lamp",
            arc_lamps.record_lamp_usage,
            cc.req("--at", "used_at"),
            cc.int_arg("--minutes", required=True),
            cc.int_arg("--exposure-id", dest="exposure_id"),
            cc.NOTES,
            permission="scheduling",
        ),
        cc.paged_command(
            "usage-list",
            "list a lamp's usage log, oldest first",
            arc_lamps.list_lamp_usage,
            (cc.CODE,),
        ),
        cc.mutate(
            "line-add",
            "add a custom catalogue line",
            lamp_lines.add_lamp_line,
            (
                sa.TYPE_REQ,
                *sa.WAVELENGTH_ARGS,
                cc.int_arg("--intensity", dest="relative_intensity", default=1000),
                cc.req("--species"),
                cc.NOTES,
            ),
        ),
        cc.row_command(
            "line-show",
            "show one catalogue line",
            lamp_lines.get_lamp_line,
            (cc.ID,),
            fields={"line_id": "id"},
        ),
        cc.paged_command(
            "line-list",
            "list catalogue lines in wavelength order",
            lamp_lines.list_lamp_lines,
            (
                sa.TYPE_ARG,
                cc.choice("--source", vs.LAMP_LINE_SOURCES),
                cc.opt("--species"),
                *sa.WINDOW_ARGS,
            ),
        ),
        cc.mutate(
            "line-update",
            "correct a custom catalogue line",
            lamp_lines.update_lamp_line,
            (
                cc.ID,
                *sa.WAVELENGTH_ARGS,
                cc.int_arg("--intensity", dest="relative_intensity"),
                cc.opt("--species"),
                cc.NOTES,
            ),
            fields={"line_id": "id"},
        ),
        cc.mutate(
            "line-delete",
            "delete a custom catalogue line no fit cites",
            lamp_lines.delete_lamp_line,
            (cc.ID,),
            fields={"line_id": "id"},
        ),
        cc.mutate_report(
            "seed-lines",
            "seed declared reference lines (idempotent)",
            lamp_lines.seed_reference_lines,
            (sa.TYPE_ARG,),
        ),
        cc.read_command(
            "catalogue",
            "show the declared reference line catalogue",
            _catalogue,
            (sa.TYPE_ARG,),
        ),
    )
