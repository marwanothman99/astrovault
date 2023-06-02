"""Shared CLI registration helpers.

Every entity group repeats the same show/list/status shapes; they are
registered here once so the per-entity modules only declare what differs
(create arguments, extra list filters, mount-style actions). Handlers keep
the ``(payload, kind)`` contract documented in :mod:`astrovault.cli`.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from typing import Any

from astrovault.registry_common import Page
from astrovault.store import Row, Store

Getter = Callable[[Store, str], Row]
StatusSetter = Callable[..., Row]
ListHandler = Callable[[Store, argparse.Namespace], tuple[Any, str]]


def add_limit_offset(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--limit", type=int, default=100)
    parser.add_argument("--offset", type=int, default=0)


def add_page_arguments(parser: argparse.ArgumentParser) -> None:
    """The paging/search/status arguments every list command accepts."""
    add_limit_offset(parser)
    parser.add_argument("--search", default=None)
    parser.add_argument("--status", default=None)


def limit_offset(args: argparse.Namespace) -> dict[str, int]:
    return {"limit": args.limit, "offset": args.offset}


def page_from_args(args: argparse.Namespace) -> Page:
    return Page(status=args.status, search=args.search, limit=args.limit, offset=args.offset)


def add_show_command(group: Any, noun: str, getter: Getter) -> None:
    show = group.add_parser("show", help=f"show one {noun}")
    show.add_argument("code")
    show.set_defaults(mutating=False, handler=lambda store, a: (getter(store, a.code), "row"))


def add_list_command(group: Any, noun: str, handler: ListHandler) -> argparse.ArgumentParser:
    """Register a list command with page arguments; caller adds extra filters.

    The handler is bound immediately, so extra ``add_argument`` calls on the
    returned parser still land before parsing happens.
    """
    listing: argparse.ArgumentParser = group.add_parser("list", help=f"list {noun}")
    add_page_arguments(listing)
    listing.set_defaults(mutating=False, handler=handler)
    return listing


def add_status_command(
    group: Any, noun: str, statuses: tuple[str, ...], setter: StatusSetter
) -> None:
    status = group.add_parser("status", help=f"change a {noun} status")
    status.add_argument("code")
    status.add_argument("status", choices=statuses)
    status.set_defaults(
        mutating=True,
        handler=lambda store, a: (
            setter(store, actor=a.actor, code=a.code, status=a.status),
            "row",
        ),
    )
