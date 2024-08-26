"""CLI surface for sites, telescopes, and instruments (declarations only)."""

from __future__ import annotations

from typing import Any

from astrovault import cli_common as cc
from astrovault import instruments, operations_brief, sites, telescopes
from astrovault.declarations import (
    INSTRUMENT_KINDS,
    INSTRUMENT_STATUSES,
    MOUNT_TYPES,
    SITE_STATUSES,
    TELESCOPE_STATUSES,
)


def register_registry(subparsers: Any) -> None:
    cc.add_group(
        subparsers,
        "site",
        "observatory sites",
        cc.mutate(
            "create",
            "register a site",
            sites.create_site,
            (
                cc.CODE,
                cc.NAME,
                cc.arg("--latitude", type=float, required=True, dest="latitude_deg"),
                cc.arg("--longitude", type=float, required=True, dest="longitude_deg"),
                cc.arg("--elevation-m", type=float, required=True, dest="elevation_m"),
                cc.text_arg("--country"),
                cc.arg("--timezone", default="UTC"),
                cc.NOTES,
            ),
        ),
        cc.show_command("site", sites.get_site),
        cc.read_command(
            "brief",
            "one site's operating picture (exit 1 if it needs attention)",
            operations_brief.site_brief,
            (cc.CODE, cc.opt("--date", "on_date")),
            fields={"site_code": "code", "on_date": "on_date"},
            exit_code=cc.exit_if("needs_attention"),
        ),
        cc.list_command("sites", sites.list_sites),
        cc.status_command("site", SITE_STATUSES, sites.set_site_status),
        permission="registry-write",
    )
    cc.add_group(
        subparsers,
        "telescope",
        "telescopes",
        cc.mutate(
            "create",
            "register a telescope",
            telescopes.create_telescope,
            (
                cc.CODE,
                cc.site_arg(),
                cc.NAME,
                cc.arg("--aperture-m", type=float, required=True, dest="aperture_m"),
                cc.arg("--focal-ratio", type=float, required=True, dest="focal_ratio"),
                cc.choice("--mount", MOUNT_TYPES, required=True, dest="mount_type"),
                cc.opt("--commissioned-on", "commissioned_on"),
                cc.opt("--hourly-rate", "hourly_rate"),
                cc.NOTES,
            ),
        ),
        cc.show_command("telescope", telescopes.get_telescope),
        cc.list_command(
            "telescopes",
            telescopes.list_telescopes,
            extra_args=(cc.site_arg(required=False),),
        ),
        cc.status_command("telescope", TELESCOPE_STATUSES, telescopes.set_telescope_status),
        permission="registry-write",
    )
    cc.add_group(
        subparsers,
        "instrument",
        "instruments",
        cc.mutate(
            "create",
            "register an instrument",
            instruments.create_instrument,
            (
                cc.CODE,
                cc.NAME,
                cc.choice("--kind", INSTRUMENT_KINDS, required=True),
                cc.text_arg("--detector"),
                cc.arg("--pixel-scale", type=float, default=None, dest="pixel_scale_arcsec"),
                cc.NOTES,
            ),
        ),
        cc.show_command("instrument", instruments.get_instrument),
        cc.list_command(
            "instruments",
            instruments.list_instruments,
            extra_args=(cc.telescope_arg(required=False),),
        ),
        cc.mutate(
            "mount",
            "mount an instrument on a telescope",
            instruments.mount_instrument,
            (cc.CODE, cc.telescope_arg()),
        ),
        cc.status_command("instrument", INSTRUMENT_STATUSES, instruments.set_instrument_status),
        cc.mutate(
            "unmount",
            "unmount an instrument",
            instruments.unmount_instrument,
            (cc.CODE,),
        ),
        cc.mutate(
            "maintenance",
            "toggle maintenance state",
            instruments.set_instrument_maintenance,
            (cc.CODE, cc.arg("--on", action="store_true", dest="in_maintenance")),
        ),
        permission="registry-write",
    )
