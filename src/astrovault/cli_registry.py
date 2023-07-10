"""CLI surface for sites, telescopes, and instruments (declarations only)."""

from __future__ import annotations

from typing import Any

from astrovault import instruments, sites, telescopes
from astrovault.cli_common import (
    Command,
    add_group,
    arg,
    list_command,
    show_command,
    status_command,
)
from astrovault.declarations import (
    INSTRUMENT_KINDS,
    MOUNT_TYPES,
    SITE_STATUSES,
    TELESCOPE_STATUSES,
)


def register_registry(subparsers: Any) -> None:
    add_group(
        subparsers,
        "site",
        "observatory sites",
        Command(
            "create",
            "register a site",
            sites.create_site,
            args=(
                arg("code"),
                arg("--name", required=True),
                arg("--latitude", type=float, required=True, dest="latitude_deg"),
                arg("--longitude", type=float, required=True, dest="longitude_deg"),
                arg("--elevation-m", type=float, required=True, dest="elevation_m"),
                arg("--country", default=""),
                arg("--timezone", default="UTC"),
                arg("--notes", default=""),
            ),
        ),
        show_command("site", sites.get_site),
        list_command("sites", sites.list_sites),
        status_command("site", SITE_STATUSES, sites.set_site_status),
    )
    add_group(
        subparsers,
        "telescope",
        "telescopes",
        Command(
            "create",
            "register a telescope",
            telescopes.create_telescope,
            args=(
                arg("code"),
                arg("--site", required=True, dest="site_code"),
                arg("--name", required=True),
                arg("--aperture-m", type=float, required=True, dest="aperture_m"),
                arg("--focal-ratio", type=float, required=True, dest="focal_ratio"),
                arg("--mount", required=True, choices=MOUNT_TYPES, dest="mount_type"),
                arg("--commissioned-on", default=None, dest="commissioned_on"),
                arg("--hourly-rate", default=None, dest="hourly_rate"),
                arg("--notes", default=""),
            ),
        ),
        show_command("telescope", telescopes.get_telescope),
        list_command(
            "telescopes",
            telescopes.list_telescopes,
            extra_args=(arg("--site", default=None, dest="site_code"),),
            fields={"site_code": "site_code"},
        ),
        status_command("telescope", TELESCOPE_STATUSES, telescopes.set_telescope_status),
    )
    add_group(
        subparsers,
        "instrument",
        "instruments",
        Command(
            "create",
            "register an instrument",
            instruments.create_instrument,
            args=(
                arg("code"),
                arg("--name", required=True),
                arg("--kind", required=True, choices=INSTRUMENT_KINDS),
                arg("--detector", default=""),
                arg("--pixel-scale", type=float, default=None, dest="pixel_scale_arcsec"),
                arg("--notes", default=""),
            ),
        ),
        show_command("instrument", instruments.get_instrument),
        list_command(
            "instruments",
            instruments.list_instruments,
            extra_args=(arg("--telescope", default=None, dest="telescope_code"),),
            fields={"telescope_code": "telescope_code"},
        ),
        Command(
            "mount",
            "mount an instrument on a telescope",
            instruments.mount_instrument,
            args=(arg("code"), arg("--telescope", required=True, dest="telescope_code")),
        ),
        Command(
            "unmount",
            "unmount an instrument",
            instruments.unmount_instrument,
            args=(arg("code"),),
        ),
        Command(
            "maintenance",
            "toggle maintenance state",
            instruments.set_instrument_maintenance,
            args=(arg("code"), arg("--on", action="store_true", dest="in_maintenance")),
        ),
    )
