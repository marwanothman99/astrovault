"""Declarative CLI registration.

A command is declared once as a :class:`Command` spec — name, help, its
arguments, the domain function, and the permission group strict-actor mode
requires for it (per command, or once per group) — and the handler plumbing (mapping the
parsed namespace onto keyword arguments, injecting the actor for mutations,
tagging the result kind) is generated here. Per-entity modules therefore
contain declarations only: no repeated lambda blocks restating every field.

Field mapping: by default each argument's ``dest`` is passed to the domain
function under the same name. ``fields`` states only renames over that
identity mapping (``{"proposal_code": "code"}`` reads ``args.code`` and
drops the identity ``code`` keyword), ``omit`` drops dests consumed by a
``derived`` value instead (scope_type/scope_code feeding an
``AssetScope``), and ``derived`` computes a keyword from the whole
namespace (for example the paging ``Page``). Identity mappings are never
restated at call sites.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
from operator import attrgetter
from typing import Any

from astrovault.registry_common import Page
from astrovault.store import Store
from astrovault.vocab_operations import PERMISSION_GROUPS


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


def req(flag: str, dest: str | None = None, **options: Any) -> Arg:
    """A required flag; ``dest`` overrides the flag-derived attribute."""
    return arg(flag, required=True, **({"dest": dest} if dest else {}), **options)


def opt(flag: str, dest: str | None = None, **options: Any) -> Arg:
    """An optional flag defaulting to None (absent means not given)."""
    return arg(flag, default=None, **({"dest": dest} if dest else {}), **options)


def choice(
    flag: str, choices: tuple[str, ...], *, required: bool = False, dest: str | None = None
) -> Arg:
    """A flag constrained to a declared vocabulary."""
    if required:
        return req(flag, dest, choices=choices)
    return opt(flag, dest, choices=choices)


def int_arg(
    flag: str, *, required: bool = False, dest: str | None = None, default: int | None = None
) -> Arg:
    """An integer flag, required or defaulting as declared."""
    if required:
        return req(flag, dest, type=int)
    return arg(flag, type=int, default=default, **({"dest": dest} if dest else {}))


def text_arg(flag: str, *, required: bool = False, dest: str | None = None) -> Arg:
    """A text flag; optional text defaults to empty, never None."""
    if required:
        return req(flag, dest)
    return arg(flag, default="", **({"dest": dest} if dest else {}))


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
    # The group an actor must hold in strict mode ("read" for
    # non-mutating commands). Declared per command or once per group via
    # add_group(permission=...); add_command refuses a command that ends
    # up with neither, so no command inherits a permission nobody chose.
    permission: str | None = field(default=None, kw_only=True)
    # For negative-but-answered reports (coverage deficits, failed verify,
    # embargoed access): derive the exit code from the payload.
    exit_code: Callable[[Any], int] | None = None
    # The domain function already returns a (payload, kind[, exit]) result
    # (export text vs summary, import partial reports, backup listing).
    raw_result: bool = False

    def __post_init__(self) -> None:
        if self.permission is not None and self.permission not in PERMISSION_GROUPS:
            raise ValueError(f"unknown permission group: {self.permission}")
        if not self.mutating and self.permission not in (None, "read"):
            raise ValueError(f"read command {self.name} must declare permission='read'")

    def handler(self) -> Callable[[Store, argparse.Namespace], tuple[Any, ...]]:
        def handle(store: Store, namespace: argparse.Namespace) -> tuple[Any, ...]:
            renamed = {attr for kw, attr in (self.fields or {}).items() if kw != attr}
            mapping = {
                item.dest: item.dest
                for item in self.args
                if item.dest not in self.omit and item.dest not in renamed
            }
            mapping.update(self.fields or {})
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
ID = arg("id", type=int)

# Repeated flag shapes, declared once so dests cannot drift: a --site
# flag always feeds site_code, a --date always on_date, and so on.
NAME = req("--name")
NOTES = text_arg("--notes")
STARTS_AT = req("--starts-at", "starts_at")
ENDS_AT = req("--ends-at", "ends_at")
REASON = text_arg("--reason")
DESCRIPTION = text_arg("--description")


def _code_flag(flag: str, dest: str, required: bool) -> Arg:
    return req(flag, dest) if required else opt(flag, dest)


def staff_arg(required: bool = True, flag: str = "--staff", dest: str = "staff_code") -> Arg:
    return _code_flag(flag, dest, required)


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


def mutate(
    name: str, help_text: str, func: Callable[..., Any], args: tuple[Arg, ...] = (), **kwargs: Any
) -> Command:
    """A mutating command declaration: actor required, permission from its group."""
    return Command(name, help_text, func, args, **kwargs)


def read_command(
    name: str, help_text: str, func: Callable[..., Any], args: tuple[Arg, ...] = (), **kwargs: Any
) -> Command:
    """A non-mutating command: read permission, no actor, report layout.

    Most reads return structured reports; row/list reads pass
    ``kind="row"``/``kind="rows"`` explicitly.
    """
    kwargs.setdefault("kind", "report")
    return Command(name, help_text, func, args, mutating=False, permission="read", **kwargs)


def row_command(
    name: str, help_text: str, func: Callable[..., Any], args: tuple[Arg, ...] = (), **kwargs: Any
) -> Command:
    """A read command returning one row."""
    return read_command(name, help_text, func, args, kind="row", **kwargs)


def rows_command(
    name: str, help_text: str, func: Callable[..., Any], args: tuple[Arg, ...] = (), **kwargs: Any
) -> Command:
    """A read command returning rows (unpaged)."""
    return read_command(name, help_text, func, args, kind="rows", **kwargs)


def mutate_report(
    name: str, help_text: str, func: Callable[..., Any], args: tuple[Arg, ...] = (), **kwargs: Any
) -> Command:
    """A mutating command returning a structured report."""
    return mutate(name, help_text, func, args, kind="report", **kwargs)


def mutate_rows(
    name: str, help_text: str, func: Callable[..., Any], args: tuple[Arg, ...] = (), **kwargs: Any
) -> Command:
    """A mutating command returning rows."""
    return mutate(name, help_text, func, args, kind="rows", **kwargs)


def code_mutate(
    name: str, help_text: str, func: Callable[..., Any], *args: Arg, **kwargs: Any
) -> Command:
    """A mutating command on one code-keyed record: CODE comes first."""
    return mutate(name, help_text, func, (CODE, *args), **kwargs)


def code_read(
    name: str, help_text: str, func: Callable[..., Any], *args: Arg, **kwargs: Any
) -> Command:
    """A read/report command on one code-keyed record: CODE first."""
    return read_command(name, help_text, func, (CODE, *args), **kwargs)


def report_command(
    name: str, help_text: str, func: Callable[..., Any], args: tuple[Arg, ...] = (), **kwargs: Any
) -> Command:
    """A paged report: --limit/--offset derived, fields from the arg dests."""
    kwargs.setdefault("omit", ("limit", "offset"))
    return read_command(
        name, help_text, func, (*args, *LIMIT_OFFSET_ARGS), derived=_LIMIT_OFFSET_DERIVED, **kwargs
    )


def partial_report(
    name: str,
    help_text: str,
    func: Callable[..., Any],
    args: tuple[Arg, ...] = (),
    *,
    key: str = "ok",
    paged: bool = True,
    **kwargs: Any,
) -> Command:
    """A report exiting 1 while its ``key`` payload flag is falsy.

    The partial-answer shape most reports share: full payload printed,
    exit 1 while the named condition stands. ``paged`` adds the
    --limit/--offset pair for reports that page their records.
    """
    if paged:
        return report_command(name, help_text, func, args, exit_code=exit_unless(key), **kwargs)
    return read_command(name, help_text, func, args, exit_code=exit_unless(key), **kwargs)


def reading_commands(
    *,
    record_name: str,
    record_help: str,
    record_func: Callable[..., Any],
    record_args: tuple[Arg, ...],
    list_name: str,
    list_help: str,
    list_func: Callable[..., Any],
    list_args: tuple[Arg, ...],
    record_kwargs: Mapping[str, Any] | None = None,
) -> tuple[Command, Command]:
    """The record-one/list-many pair every reading/check child declares."""
    return (
        mutate(record_name, record_help, record_func, record_args, **(record_kwargs or {})),
        paged_command(list_name, list_help, list_func, list_args),
    )


def add_command(subparsers: Any, command: Command) -> None:
    """Register one command spec on a subparsers action."""
    if command.permission is None:
        raise ValueError(f"command {command.name} declares no permission group")
    parser = subparsers.add_parser(command.name, help=command.help)
    for item in command.args:
        parser.add_argument(*item.names, **item.options)
    parser.set_defaults(
        mutating=command.mutating, permission=command.permission, handler=command.handler()
    )


def add_group(
    subparsers: Any, name: str, help_text: str, *commands: Command, permission: str | None = None
) -> None:
    """Register a command group; ``permission`` fills commands without one.

    Most groups mutate under one permission group (scheduling, safety,
    billing); declaring it once here keeps each command spec about its
    own arguments. A command may still declare its own to differ.
    """
    if permission is not None and permission not in PERMISSION_GROUPS:
        raise ValueError(f"unknown permission group: {permission}")
    group = subparsers.add_parser(name, help=help_text).add_subparsers(dest="action", required=True)
    for command in commands:
        if command.permission is None and permission is not None:
            command = replace(command, permission=permission)
        add_command(group, command)


def scheduling_group(subparsers: Any, name: str, help_text: str, *commands: Command) -> None:
    """A group whose mutations need the scheduling permission."""
    add_group(subparsers, name, help_text, *commands, permission="scheduling")


def registry_group(subparsers: Any, name: str, help_text: str, *commands: Command) -> None:
    """A group whose mutations need the registry-write permission."""
    add_group(subparsers, name, help_text, *commands, permission="registry-write")


def billing_group(subparsers: Any, name: str, help_text: str, *commands: Command) -> None:
    """A group whose mutations need the billing permission."""
    add_group(subparsers, name, help_text, *commands, permission="billing")


def safety_group(subparsers: Any, name: str, help_text: str, *commands: Command) -> None:
    """A group whose mutations need the safety permission."""
    add_group(subparsers, name, help_text, *commands, permission="safety")


def admin_group(subparsers: Any, name: str, help_text: str, *commands: Command) -> None:
    """A group whose mutations need the admin permission."""
    add_group(subparsers, name, help_text, *commands, permission="admin")


def backup_group(subparsers: Any, name: str, help_text: str, *commands: Command) -> None:
    """A group whose mutations need the backup permission."""
    add_group(subparsers, name, help_text, *commands, permission="backup")


def page_from_args(args: argparse.Namespace) -> Page:
    return Page(status=args.status, search=args.search, limit=args.limit, offset=args.offset)


LIMIT_OFFSET_ARGS = (arg("--limit", type=int, default=100), arg("--offset", type=int, default=0))
PAGE_ARGS = (*LIMIT_OFFSET_ARGS, arg("--search", default=None), arg("--status", default=None))
_LIMIT_OFFSET_DERIVED: dict[str, Callable[[argparse.Namespace], Any]] = {
    "limit": attrgetter("limit"),
    "offset": attrgetter("offset"),
}


def show_command(noun: str, getter: Callable[..., Any]) -> Command:
    return row_command("show", f"show one {noun}", getter, (CODE,))


def status_command(
    noun: str, statuses: tuple[str, ...], setter: Callable[..., Any], permission: str | None = None
) -> Command:
    """A lifecycle status command; permission defaults to the group's."""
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
    derived: Mapping[str, Callable[[argparse.Namespace], Any]] | None = None,
    omit: tuple[str, ...] = (),
) -> Command:
    """The paged list shape: --limit/--offset/--search/--status plus filters.

    ``derived``/``omit`` cover extra flags needing conversion before
    they reach the domain (for example --gold/--no-gold to 1/0).
    """
    return read_command(
        name,
        f"list {noun}",
        func,
        (*PAGE_ARGS, *extra_args),
        fields=fields,
        omit=("limit", "offset", "search", "status", *omit),
        derived={"page": page_from_args, **(derived or {})},
        kind="rows",
    )


def paged_command(
    name: str,
    help_text: str,
    func: Callable[..., Any],
    args: tuple[Arg, ...] = (),
    *,
    fields: Mapping[str, str] | None = None,
) -> Command:
    """A read command taking --limit/--offset but no search/status page."""
    return read_command(
        name,
        help_text,
        func,
        (*args, *LIMIT_OFFSET_ARGS),
        fields=fields,
        omit=("limit", "offset"),
        derived=_LIMIT_OFFSET_DERIVED,
        kind="rows",
    )


def exit_if(key: str) -> Callable[[Any], int]:
    """Exit 1 when the payload's ``key`` is truthy (a partial answer)."""
    return lambda payload: 1 if payload[key] else 0


def exit_unless(key: str) -> Callable[[Any], int]:
    """Exit 1 when the payload's ``key`` is falsy (a partial answer)."""
    return lambda payload: 0 if payload[key] else 1


@dataclass(frozen=True)
class Entity:
    """The code-keyed entity behind a show/list/status trio.

    Declaring the noun, lifecycle vocabulary, and domain functions as
    one spec lets both a plain group (spreading ``entity_commands``)
    and a ``system_group`` share exactly the same trio shape.
    """

    noun: str
    plural: str
    getter: Callable[..., Any]
    lister: Callable[..., Any]
    statuses: tuple[str, ...]
    setter: Callable[..., Any]
    list_extra: tuple[Arg, ...] = ()
    status_permission: str | None = None


def entity_commands(entity: Entity) -> tuple[Command, Command, Command]:
    """The show/list/status trio every code-keyed entity declares.

    Groups spread this into their command tuple and add their own
    create/action commands around it, so the trio's shape (and its
    help wording) exists once instead of per entity.
    """
    return (
        show_command(entity.noun, entity.getter),
        list_command(entity.plural, entity.lister, extra_args=entity.list_extra),
        status_command(entity.noun, entity.statuses, entity.setter, entity.status_permission),
    )


def system_group(
    subparsers: Any,
    name: str,
    help_text: str,
    *commands: Command,
    entity: Entity,
    permission: str = "registry-write",
) -> None:
    """One code-keyed system group: create, show/list/status, extras.

    The first command is the entity's create verb; the shared
    show/list/status trio follows it, then any subsystem-specific
    commands (readings, reports, events). Facility groups use this
    shape, with enclosure mutations under ``safety`` and the rest
    under the default ``registry-write`` permission.
    """
    if not commands:
        raise ValueError(f"system group {name} declares no create command")
    add_group(
        subparsers,
        name,
        help_text,
        commands[0],
        *entity_commands(entity),
        *commands[1:],
        permission=permission,
    )
