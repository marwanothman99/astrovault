"""CLI surface for sites, telescopes, and instruments (declarations only)."""

from __future__ import annotations

from typing import Any

from astrovault import cli_common as cc
from astrovault import instruments, sites, telescopes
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
        cc.Command(
            "create",
            "register a site",
            sites.create_site,
            args=(
                cc.CODE,
                cc.NAME,
                cc.arg("--latitude", type=float, required=True, dest="latitude_deg"),
                cc.arg("--longitude", type=float, required=True, dest="longitude_deg"),
                cc.arg("--elevation-m", type=float, required=True, dest="elevation_m"),
                cc.arg("--country", default=""),
                cc.arg("--timezone", default="UTC"),
                cc.NOTES,
            ),
            permission="registry-write",
        ),
        cc.show_command("site", sites.get_site),
        cc.list_command("sites", sites.list_sites),
        cc.status_command("site", SITE_STATUSES, sites.set_site_status, "registry-write"),
    )
    cc.add_group(
        subparsers,
        "telescope",
        "telescopes",
        cc.Command(
            "create",
            "register a telescope",
            telescopes.create_telescope,
            args=(
                cc.CODE,
                cc.site_arg(),
                cc.NAME,
                cc.arg("--aperture-m", type=float, required=True, dest="aperture_m"),
                cc.arg("--focal-ratio", type=float, required=True, dest="focal_ratio"),
                cc.arg("--mount", required=True, choices=MOUNT_TYPES, dest="mount_type"),
                cc.arg("--commissioned-on", default=None, dest="commissioned_on"),
                cc.arg("--hourly-rate", default=None, dest="hourly_rate"),
                cc.NOTES,
            ),
            permission="registry-write",
        ),
        cc.show_command("telescope", telescopes.get_telescope),
        cc.list_command(
            "telescopes",
            telescopes.list_telescopes,
            extra_args=(cc.site_arg(required=False),),
        ),
        cc.status_command(
            "telescope", TELESCOPE_STATUSES, telescopes.set_telescope_status, "registry-write"
        ),
    )
    cc.add_group(
        subparsers,
        "instrument",
        "instruments",
        cc.Command(
            "create",
            "register an instrument",
            instruments.create_instrument,
            args=(
                cc.CODE,
                cc.NAME,
                cc.arg("--kind", required=True, choices=INSTRUMENT_KINDS),
                cc.arg("--detector", default=""),
                cc.arg("--pixel-scale", type=float, default=None, dest="pixel_scale_arcsec"),
                cc.NOTES,
            ),
            permission="registry-write",
        ),
        cc.show_command("instrument", instruments.get_instrument),
        cc.list_command(
            "instruments",
            instruments.list_instruments,
            extra_args=(cc.telescope_arg(required=False),),
        ),
        cc.Command(
            "mount",
            "mount an instrument on a telescope",
            instruments.mount_instrument,
            args=(cc.CODE, cc.telescope_arg()),
            permission="registry-write",
        ),
        cc.status_command(
            "instrument", INSTRUMENT_STATUSES, instruments.set_instrument_status, "registry-write"
        ),
        cc.Command(
            "unmount",
            "unmount an instrument",
            instruments.unmount_instrument,
            args=(cc.CODE,),
            permission="registry-write",
        ),
        cc.Command(
            "maintenance",
            "toggle maintenance state",
            instruments.set_instrument_maintenance,
            args=(cc.CODE, cc.arg("--on", action="store_true", dest="in_maintenance")),
            permission="registry-write",
        ),
    )
