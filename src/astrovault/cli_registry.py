"""CLI surface for sites, telescopes, and instruments (declarations only)."""

from __future__ import annotations

from typing import Any

from astrovault import cli_args as ca
from astrovault import cli_command as cmd
from astrovault import cli_groups as cg
from astrovault import instruments, operations_brief, sites, telescopes
from astrovault import vocab_registry as vr


def register_registry(subparsers: Any) -> None:
    cg.registry_group(
        subparsers,
        "site",
        "observatory sites",
        cmd.mutate(
            "create",
            "register a site",
            sites.create_site,
            (
                ca.CODE,
                ca.NAME,
                ca.arg("--latitude", type=float, required=True, dest="latitude_deg"),
                ca.arg("--longitude", type=float, required=True, dest="longitude_deg"),
                ca.arg("--elevation-m", type=float, required=True, dest="elevation_m"),
                ca.text_arg("--country"),
                ca.arg("--timezone", default="UTC"),
                ca.NOTES,
            ),
        ),
        cmd.show_command("site", sites.get_site),
        cmd.read_command(
            "brief",
            "one site's operating picture (exit 1 if it needs attention)",
            operations_brief.site_brief,
            (ca.CODE, ca.opt("--date", "on_date")),
            fields={"site_code": "code"},
            exit_code=cmd.exit_if("needs_attention"),
        ),
        cmd.list_command("sites", sites.list_sites),
        cmd.status_command("site", vr.SITE_STATUSES, sites.set_site_status),
    )
    cg.registry_group(
        subparsers,
        "telescope",
        "telescopes",
        cmd.mutate(
            "create",
            "register a telescope",
            telescopes.create_telescope,
            (
                ca.CODE,
                ca.site_arg(),
                ca.NAME,
                ca.arg("--aperture-m", type=float, required=True, dest="aperture_m"),
                ca.arg("--focal-ratio", type=float, required=True, dest="focal_ratio"),
                ca.choice("--mount", vr.MOUNT_TYPES, required=True, dest="mount_type"),
                ca.opt("--commissioned-on", "commissioned_on"),
                ca.opt("--hourly-rate", "hourly_rate"),
                ca.NOTES,
            ),
        ),
        cmd.show_command("telescope", telescopes.get_telescope),
        cmd.list_command(
            "telescopes", telescopes.list_telescopes, extra_args=(ca.site_arg(required=False),)
        ),
        cmd.status_command("telescope", vr.TELESCOPE_STATUSES, telescopes.set_telescope_status),
    )
    cg.registry_group(
        subparsers,
        "instrument",
        "instruments",
        cmd.mutate(
            "create",
            "register an instrument",
            instruments.create_instrument,
            (
                ca.CODE,
                ca.NAME,
                ca.choice("--kind", vr.INSTRUMENT_KINDS, required=True),
                ca.text_arg("--detector"),
                ca.arg("--pixel-scale", type=float, default=None, dest="pixel_scale_arcsec"),
                ca.NOTES,
            ),
        ),
        cmd.show_command("instrument", instruments.get_instrument),
        cmd.list_command(
            "instruments",
            instruments.list_instruments,
            extra_args=(ca.telescope_arg(required=False),),
        ),
        cmd.mutate(
            "mount",
            "mount an instrument on a telescope",
            instruments.mount_instrument,
            (ca.CODE, ca.telescope_arg()),
        ),
        cmd.status_command("instrument", vr.INSTRUMENT_STATUSES, instruments.set_instrument_status),
        cmd.mutate("unmount", "unmount an instrument", instruments.unmount_instrument, (ca.CODE,)),
        cmd.mutate(
            "maintenance",
            "toggle maintenance state",
            instruments.set_instrument_maintenance,
            (ca.CODE, ca.arg("--on", action="store_true", dest="in_maintenance")),
        ),
    )
