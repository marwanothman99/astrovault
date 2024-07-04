"""Declarative CLI registration.

A command is declared once as a :class:`Command` spec — name, help, its
arguments, the domain function, and the permission group strict-actor mode
requires for it — and the handler plumbing (mapping the
parsed namespace onto keyword arguments, injecting the actor for mutations,
tagging the result kind) is generated here. Per-entity modules therefore
contain declarations only: no repeated lambda blocks restating every field.

Field mapping: by default each argument's ``dest`` is passed to the domain
function under the same name. ``fields`` overrides that mapping
(``{"proposal_code": "code"}`` reads ``args.code``), ``omit`` drops dests
consumed by a ``derived`` value instead (scope_type/scope_code feeding an
``AssetScope``), and ``derived`` computes a keyword from the whole
namespace (for example the paging ``Page``). List commands pass their
extra filter dests through by default, so identity mappings are not
restated at every call site.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from operator import attrgetter
from typing import Any

from astrovault.declarations import PERMISSION_GROUPS
from astrovault.registry_common import Page
from astrovault.store import Store


@dataclass(frozen=True)
class Arg:
    """One argparse argument: its flags/positional name plus add_argument options."""

    names: tuple[str, ...]
    options: Mapping[str, Any] = field(default_factory=dict)

    @property
    def dest(self) -> str:
        if "dest" in self.options:
            return str(self.options["dest"])
        for name in self.names:
            if name.startswith("--"):
                return name[2:].replace("-", "_")
        return self.names[0]


def arg(*names: str, **options: Any) -> Arg:
    return Arg(names, options)


@dataclass(frozen=True)
class Command:
    """One CLI command bound to one domain function."""

    name: str
    help: str
    func: Callable[..., Any]
    args: tuple[Arg, ...] = ()
    fields: Mapping[str, str] | None = None
    omit: tuple[str, ...] = ()
    derived: Mapping[str, Callable[[argparse.Namespace], Any]] = field(default_factory=dict)
    mutating: bool = True
    kind: str = "row"
    # Required at every declaration site: the group an actor must hold in
    # strict mode ("read" for non-mutating commands). No default, so a new
    # command cannot silently inherit a permission nobody chose.
    permission: str = field(kw_only=True)
    # For negative-but-answered reports (coverage deficits, failed verify,
    # embargoed access): derive the exit code from the payload.
    exit_code: Callable[[Any], int] | None = None
    # The domain function already returns a (payload, kind[, exit]) result
    # (export text vs summary, import partial reports, backup listing).
    raw_result: bool = False

    def __post_init__(self) -> None:
        if self.permission not in PERMISSION_GROUPS:
            raise ValueError(f"unknown permission group: {self.permission}")
        if not self.mutating and self.permission != "read":
            raise ValueError(f"read command {self.name} must declare permission='read'")

    def handler(self) -> Callable[[Store, argparse.Namespace], tuple[Any, ...]]:
        def handle(store: Store, namespace: argparse.Namespace) -> tuple[Any, ...]:
            mapping = self.fields
            if mapping is None:
                mapping = {item.dest: item.dest for item in self.args if item.dest not in self.omit}
            kwargs: dict[str, Any] = {
                keyword: getattr(namespace, attribute) for keyword, attribute in mapping.items()
            }
            kwargs.update({keyword: derive(namespace) for keyword, derive in self.derived.items()})
            if self.mutating:
                kwargs["actor"] = namespace.actor
            payload = self.func(store, **kwargs)
            if self.raw_result:
                return tuple(payload)
            if self.exit_code is not None:
                return payload, self.kind, self.exit_code(payload)
            return payload, self.kind

        return handle


# The code positional nearly every command takes, declared once.
CODE = arg("code")

# Repeated flag shapes, declared once so dests cannot drift: a --site
# flag always feeds site_code, a --date always on_date, and so on.
NAME = arg("--name", required=True)
NOTES = arg("--notes", default="")


def _code_flag(flag: str, dest: str, required: bool) -> Arg:
    if required:
        return arg(flag, required=True, dest=dest)
    return arg(flag, default=None, dest=dest)


def site_arg(required: bool = True) -> Arg:
    return _code_flag("--site", "site_code", required)


def telescope_arg(required: bool = True) -> Arg:
    return _code_flag("--telescope", "telescope_code", required)


def instrument_arg(required: bool = True) -> Arg:
    return _code_flag("--instrument", "instrument_code", required)


def target_arg(required: bool = True) -> Arg:
    return _code_flag("--target", "target_code", required)


def date_arg() -> Arg:
    return arg("--date", required=True, dest="on_date")


def read_command(name: str, help_text: str, func: Callable[..., Any], **kwargs: Any) -> Command:
    """A non-mutating command: read permission, no actor, report layout.

    Most reads return structured reports; row/list reads pass
    ``kind="row"``/``kind="rows"`` explicitly.
    """
    kwargs.setdefault("kind", "report")
    return Command(name, help_text, func, mutating=False, permission="read", **kwargs)


def add_command(subparsers: Any, command: Command) -> None:
    """Register one command spec on a subparsers action."""
    parser = subparsers.add_parser(command.name, help=command.help)
    for item in command.args:
        parser.add_argument(*item.names, **item.options)
    parser.set_defaults(
        mutating=command.mutating, permission=command.permission, handler=command.handler()
    )


def add_group(subparsers: Any, name: str, help_text: str, *commands: Command) -> None:
    group = subparsers.add_parser(name, help=help_text).add_subparsers(dest="action", required=True)
    for command in commands:
        add_command(group, command)


def page_from_args(args: argparse.Namespace) -> Page:
    return Page(status=args.status, search=args.search, limit=args.limit, offset=args.offset)


LIMIT_OFFSET_ARGS = (arg("--limit", type=int, default=100), arg("--offset", type=int, default=0))
PAGE_ARGS = (*LIMIT_OFFSET_ARGS, arg("--search", default=None), arg("--status", default=None))
_LIMIT_OFFSET_DERIVED: dict[str, Callable[[argparse.Namespace], Any]] = {
    "limit": attrgetter("limit"),
    "offset": attrgetter("offset"),
}


def show_command(noun: str, getter: Callable[..., Any]) -> Command:
    return read_command("show", f"show one {noun}", getter, args=(CODE,), kind="row")


def status_command(
    noun: str, statuses: tuple[str, ...], setter: Callable[..., Any], permission: str
) -> Command:
    return Command(
        "status",
        f"change a {noun} status",
        setter,
        args=(arg("code"), arg("status", choices=statuses)),
        permission=permission,
    )


def list_command(
    noun: str,
    func: Callable[..., Any],
    *,
    extra_args: tuple[Arg, ...] = (),
    fields: Mapping[str, str] | None = None,
    name: str = "list",
) -> Command:
    """The paged list shape: --limit/--offset/--search/--status plus filters."""
    return read_command(
        name,
        f"list {noun}",
        func,
        args=(*PAGE_ARGS, *extra_args),
        fields=fields if fields is not None else {item.dest: item.dest for item in extra_args},
        derived={"page": page_from_args},
        kind="rows",
    )


def paged_command(
    name: str,
    help_text: str,
    func: Callable[..., Any],
    *,
    args: tuple[Arg, ...] = (),
    fields: Mapping[str, str] | None = None,
) -> Command:
    """A read command taking --limit/--offset but no search/status page."""
    return read_command(
        name,
        help_text,
        func,
        args=(*args, *LIMIT_OFFSET_ARGS),
        fields=fields if fields is not None else {item.dest: item.dest for item in args},
        derived=_LIMIT_OFFSET_DERIVED,
        kind="rows",
    )


def exit_if(key: str) -> Callable[[Any], int]:
    """Exit 1 when the payload's ``key`` is truthy (a partial answer)."""
    return lambda payload: 1 if payload[key] else 0


def exit_unless(key: str) -> Callable[[Any], int]:
    """Exit 1 when the payload's ``key`` is falsy (a partial answer)."""
    return lambda payload: 0 if payload[key] else 1
