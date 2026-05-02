"""CLI declarations for the ``lamp`` group: arc lamps and lines.

Declarations only; domain rules live in ``arc_lamps`` and
``lamp_lines``. Lamp registry work needs ``registry-write``;
usage logging is observing work and needs ``scheduling``.

Why lamps are their own group
-----------------------------
Arc-lamp work is calibration infrastructure, not observing: the
operator maintaining the lamp catalogue is answering "what do
we know about this lamp and its lines", while the operator
taking a wavelength solution is answering "what did tonight's
arc frame say". Keeping the catalogue commands in their own
module keeps that distinction in the help text, where a new
operator learns the system. The declarations here are thin on
purpose -- every rule about which lamp kinds exist, which
lines may be recorded, and when a lamp is retired lives in the
domain modules, and this file only states flags, dests, and
permission groups.

Permissions
-----------
Catalogue maintenance is a registry write: it changes what
future calibrations will trust, so it is not available to a
read-only role, and it is not bundled with scheduling merely
because lamps are used during observing. Line deletions are
audited domain events, declared as mutations like any other;
there is no silent catalogue edit anywhere in this group.

Catalogue hygiene
-----------------
A lamp catalogue with stale lines produces wavelength
solutions that fit beautifully to the wrong wavelengths. The
catalogue commands therefore make line provenance and lamp
status first-class, and retirement is a status with history,
not a deletion that orphans the solutions fitted against it.

Retirement keeps history
-----------------------
A retired lamp's lines remain readable and its past solutions
remain traceable. Deleting the lamp would orphan every
calibration that used it; retirement stops new use while
preserving the chain of evidence, which is the pattern for
every catalogue in the system.

Line lists are data with provenance
----------------------------------
Arc lines carry their source catalogue in the record, because
a wavelength is only as trustworthy as the list it came from.
When a catalogue is revised, the lines it supplied can be
found and re-examined instead of hunted.

Lamp status gates use
---------------------
A retired lamp cannot anchor a new solution, enforced in the
domain and visible in the catalogue. The gate prevents the
quiet error of calibrating tonight's spectra against a lamp
that was replaced because its lines had shifted.
"""

from __future__ import annotations

from typing import Any

from astrovault import arc_lamps, lamp_lines
from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import cli_spectroscopy_args as sa
from astrovault import vocab_spectroscopy as vs
from astrovault.store import Store


def _catalogue(store: Store, lamp_type: str | None = None) -> dict[str, object]:
    """Declared reference catalogue; the store is unused by design."""
    del store
    return lamp_lines.reference_catalogue(lamp_type)


def lamp_group(subparsers: Any) -> None:
    """Lamp registry, usage log, and the line catalogue."""
    cg.registry_group(
        subparsers,
        "lamp",
        "arc calibration lamps and the lamp-line catalogue",
        cmd.mutate(
            "create",
            "register an arc lamp on a spectrograph",
            arc_lamps.create_lamp,
            (
                ca.CODE,
                ca.instrument_arg(),
                sa.TYPE_REQ,
                ca.int_arg("--lifetime-hours", dest="lifetime_hours", required=True),
                ca.arg("--status", choices=vs.LAMP_STATUSES, default="spare"),
                ca.opt("--installed-on", "installed_on"),
                ca.int_arg("--used-minutes", dest="used_minutes", default=0),
                ca.NOTES,
            ),
        ),
        *cg.entity_commands(
            cg.Entity(
                "arc lamp",
                "arc lamps",
                arc_lamps.get_lamp,
                arc_lamps.list_lamps,
                vs.LAMP_STATUSES,
                arc_lamps.set_lamp_status,
                list_extra=(ca.instrument_arg(required=False), sa.TYPE_ARG),
            )
        ),
        cmd.code_mutate(
            "update",
            "correct lifetime rating, installation date, or notes",
            arc_lamps.update_lamp,
            ca.int_arg("--lifetime-hours", dest="lifetime_hours"),
            ca.opt("--installed-on", "installed_on"),
            ca.NOTES,
        ),
        cmd.code_mutate(
            "usage-record",
            "log arc minutes against an installed lamp",
            arc_lamps.record_lamp_usage,
            ca.req("--at", "used_at"),
            ca.int_arg("--minutes", required=True),
            ca.int_arg("--exposure-id", dest="exposure_id"),
            ca.NOTES,
            permission="scheduling",
        ),
        cmd.paged_command(
            "usage-list",
            "list a lamp's usage log, oldest first",
            arc_lamps.list_lamp_usage,
            (ca.CODE,),
        ),
        cmd.mutate(
            "line-add",
            "add a custom catalogue line",
            lamp_lines.add_lamp_line,
            (
                sa.TYPE_REQ,
                *sa.WAVELENGTH_ARGS,
                ca.int_arg("--intensity", dest="relative_intensity", default=1000),
                ca.req("--species"),
                ca.NOTES,
            ),
        ),
        cmd.row_command(
            "line-show",
            "show one catalogue line",
            lamp_lines.get_lamp_line,
            (ca.ID,),
            fields={"line_id": "id"},
        ),
        cmd.paged_command(
            "line-list",
            "list catalogue lines in wavelength order",
            lamp_lines.list_lamp_lines,
            (
                sa.TYPE_ARG,
                ca.choice("--source", vs.LAMP_LINE_SOURCES),
                ca.opt("--species"),
                *sa.WINDOW_ARGS,
            ),
        ),
        cmd.mutate(
            "line-update",
            "correct a custom catalogue line",
            lamp_lines.update_lamp_line,
            (
                ca.ID,
                *sa.WAVELENGTH_ARGS,
                ca.int_arg("--intensity", dest="relative_intensity"),
                ca.opt("--species"),
                ca.NOTES,
            ),
            fields={"line_id": "id"},
        ),
        cmd.mutate(
            "line-delete",
            "delete a custom catalogue line no fit cites",
            lamp_lines.delete_lamp_line,
            (ca.ID,),
            fields={"line_id": "id"},
        ),
        cmd.mutate_report(
            "seed-lines",
            "seed declared reference lines (idempotent)",
            lamp_lines.seed_reference_lines,
            (sa.TYPE_ARG,),
        ),
        cmd.read_command(
            "catalogue",
            "show the declared reference line catalogue",
            _catalogue,
            (sa.TYPE_ARG,),
        ),
    )
