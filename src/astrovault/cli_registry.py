"""CLI surface for sites, telescopes, instruments, institutions, people."""

from __future__ import annotations

import argparse
from typing import Any

from astrovault import instruments, sites, telescopes
from astrovault.declarations import (
    INSTRUMENT_KINDS,
    MOUNT_TYPES,
    SITE_STATUSES,
    TELESCOPE_STATUSES,
)


def _page(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--search", default=None)
    parser.add_argument("--status", default=None)


def register_registry(subparsers: Any) -> None:
    _sites(subparsers)
    _telescopes(subparsers)
    _instruments(subparsers)


def _sites(subparsers: Any) -> None:
    group = subparsers.add_parser("site", help="observatory sites").add_subparsers(
        dest="action", required=True
    )
    create = group.add_parser("create", help="register a site")
    create.add_argument("code")
    create.add_argument("--name", required=True)
    create.add_argument("--latitude", type=float, required=True, dest="latitude_deg")
    create.add_argument("--longitude", type=float, required=True, dest="longitude_deg")
    create.add_argument("--elevation-m", type=float, required=True, dest="elevation_m")
    create.add_argument("--country", default="")
    create.add_argument("--timezone", default="UTC")
    create.add_argument("--notes", default="")
    create.set_defaults(
        mutating=True,
        handler=lambda store, a: (
            sites.create_site(
                store,
                actor=a.actor,
                code=a.code,
                name=a.name,
                latitude_deg=a.latitude_deg,
                longitude_deg=a.longitude_deg,
                elevation_m=a.elevation_m,
                country=a.country,
                timezone=a.timezone,
                notes=a.notes,
            ),
            "row",
        ),
    )
    show = group.add_parser("show", help="show one site")
    show.add_argument("code")
    show.set_defaults(
        mutating=False, handler=lambda store, a: (sites.get_site(store, a.code), "row")
    )
    listing = group.add_parser("list", help="list sites")
    _page(listing)
    listing.set_defaults(
        mutating=False,
        handler=lambda store, a: (
            sites.list_sites(
                store, status=a.status, search=a.search, limit=a.limit, offset=a.offset
            ),
            "rows",
        ),
    )
    status = group.add_parser("status", help="change a site status")
    status.add_argument("code")
    status.add_argument("status", choices=SITE_STATUSES)
    status.set_defaults(
        mutating=True,
        handler=lambda store, a: (
            sites.set_site_status(store, actor=a.actor, code=a.code, status=a.status),
            "row",
        ),
    )


def _telescopes(subparsers: Any) -> None:
    group = subparsers.add_parser("telescope", help="telescopes").add_subparsers(
        dest="action", required=True
    )
    create = group.add_parser("create", help="register a telescope")
    create.add_argument("code")
    create.add_argument("--site", required=True, dest="site_code")
    create.add_argument("--name", required=True)
    create.add_argument("--aperture-m", type=float, required=True, dest="aperture_m")
    create.add_argument("--focal-ratio", type=float, required=True, dest="focal_ratio")
    create.add_argument("--mount", required=True, choices=MOUNT_TYPES, dest="mount_type")
    create.add_argument("--commissioned-on", default=None, dest="commissioned_on")
    create.add_argument("--notes", default="")
    create.set_defaults(
        mutating=True,
        handler=lambda store, a: (
            telescopes.create_telescope(
                store,
                actor=a.actor,
                code=a.code,
                site_code=a.site_code,
                name=a.name,
                aperture_m=a.aperture_m,
                focal_ratio=a.focal_ratio,
                mount_type=a.mount_type,
                commissioned_on=a.commissioned_on,
                notes=a.notes,
            ),
            "row",
        ),
    )
    show = group.add_parser("show", help="show one telescope")
    show.add_argument("code")
    show.set_defaults(
        mutating=False, handler=lambda store, a: (telescopes.get_telescope(store, a.code), "row")
    )
    listing = group.add_parser("list", help="list telescopes")
    _page(listing)
    listing.add_argument("--site", default=None, dest="site_code")
    listing.set_defaults(
        mutating=False,
        handler=lambda store, a: (
            telescopes.list_telescopes(
                store,
                status=a.status,
                site_code=a.site_code,
                search=a.search,
                limit=a.limit,
                offset=a.offset,
            ),
            "rows",
        ),
    )
    status = group.add_parser("status", help="change a telescope status")
    status.add_argument("code")
    status.add_argument("status", choices=TELESCOPE_STATUSES)
    status.set_defaults(
        mutating=True,
        handler=lambda store, a: (
            telescopes.set_telescope_status(store, actor=a.actor, code=a.code, status=a.status),
            "row",
        ),
    )


def _instruments(subparsers: Any) -> None:
    group = subparsers.add_parser("instrument", help="instruments").add_subparsers(
        dest="action", required=True
    )
    create = group.add_parser("create", help="register an instrument")
    create.add_argument("code")
    create.add_argument("--name", required=True)
    create.add_argument("--kind", required=True, choices=INSTRUMENT_KINDS)
    create.add_argument("--detector", default="")
    create.add_argument("--pixel-scale", type=float, default=None, dest="pixel_scale_arcsec")
    create.add_argument("--notes", default="")
    create.set_defaults(
        mutating=True,
        handler=lambda store, a: (
            instruments.create_instrument(
                store,
                actor=a.actor,
                code=a.code,
                name=a.name,
                kind=a.kind,
                detector=a.detector,
                pixel_scale_arcsec=a.pixel_scale_arcsec,
                notes=a.notes,
            ),
            "row",
        ),
    )
    show = group.add_parser("show", help="show one instrument")
    show.add_argument("code")
    show.set_defaults(
        mutating=False,
        handler=lambda store, a: (instruments.get_instrument(store, a.code), "row"),
    )
    listing = group.add_parser("list", help="list instruments")
    _page(listing)
    listing.add_argument("--telescope", default=None, dest="telescope_code")
    listing.set_defaults(
        mutating=False,
        handler=lambda store, a: (
            instruments.list_instruments(
                store,
                status=a.status,
                telescope_code=a.telescope_code,
                search=a.search,
                limit=a.limit,
                offset=a.offset,
            ),
            "rows",
        ),
    )
    mount = group.add_parser("mount", help="mount an instrument on a telescope")
    mount.add_argument("code")
    mount.add_argument("--telescope", required=True, dest="telescope_code")
    mount.set_defaults(
        mutating=True,
        handler=lambda store, a: (
            instruments.mount_instrument(
                store, actor=a.actor, code=a.code, telescope_code=a.telescope_code
            ),
            "row",
        ),
    )
    unmount = group.add_parser("unmount", help="unmount an instrument")
    unmount.add_argument("code")
    unmount.set_defaults(
        mutating=True,
        handler=lambda store, a: (
            instruments.unmount_instrument(store, actor=a.actor, code=a.code),
            "row",
        ),
    )
    maintenance = group.add_parser("maintenance", help="toggle maintenance state")
    maintenance.add_argument("code")
    maintenance.add_argument("--on", action="store_true", dest="in_maintenance")
    maintenance.set_defaults(
        mutating=True,
        handler=lambda store, a: (
            instruments.set_instrument_maintenance(
                store, actor=a.actor, code=a.code, in_maintenance=a.in_maintenance
            ),
            "row",
        ),
    )
