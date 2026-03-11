"""Registering declared commands and groups on the parser.

Split from ``cli_common`` at the registration seam: ``add_group``
fills a permission group once per group so each command spec stays
about its own arguments, and no command inherits a permission
nobody chose -- ``add_command`` refuses a spec with neither a
per-command nor a per-group permission.

Permissions are chosen, never inherited by accident
--------------------------------------------------
Every command runs under a permission group, and the group is a
security decision: it decides which operator roles may invoke
the command at all. Declaring the group once per CLI group --
reads, scheduling, registry writes, administration -- keeps
that decision visible at the top of each module, where a
reviewer reads it before the individual commands. A command
that needs a stricter group than its siblings states it
explicitly and the explicit statement wins; what is never
allowed is a command with no group, which ``add_command``
refuses at registration time, before the parser ever runs. A
missing permission is therefore a startup failure in
development, not a silent grant in production.

Entity command bundles
----------------------
Code-keyed entities share a command shape -- create, show,
list, status, update -- and the bundle helpers here generate
that shape from one declaration, so forty entities cannot drift
into forty dialects of the same five commands. The bundle is a
declaration, not a framework: an entity whose lifecycle does
not fit the shape declares its commands individually and says
why in its module docstring. Forcing an ill-fitting entity into
the bundle to save lines is how status commands acquire
side effects nobody declared.

Registration order
------------------
Groups register in the order the top-level CLI lists them, and
that order is the order ``--help`` presents. It is grouped by
operator workflow -- observing first, then the registries that
support it, then administration -- rather than alphabetically,
because the help text is documentation for a person at a
terminal at 3 a.m., and workflow order is the order they think
in.

Groups are permission boundaries
-------------------------------
A CLI group is where a permission decision is stated for a
family of commands, so the group list is also the system's
permission map. Adding a command to an existing group is a
claim that its risk matches the family's; a command whose risk
differs states its own group explicitly, and the exception is
visible in its declaration rather than buried in a handler.

Help order is workflow order
----------------------------
Within a group, commands appear in the order an operator
performs them -- create before show before status -- not
alphabetically. The declaration order is therefore part of the
documentation, and reordering commands is a documentation
change reviewed as one.

Bundles declare their exceptions
-------------------------------
An entity using the standard command bundle but needing one
different command declares the bundle without that command and
adds its own, visibly. The exception is readable in the
declaration; nothing about the bundle silently changes shape
based on flags nobody remembers setting.

Registration failures are startup failures
-----------------------------------------
A command without a permission, a duplicate name, or a bundle
exception that collides fails when the parser is built, in
development and in tests, not when an operator invokes it at
night. Wiring errors should be the loudest errors in the
system, and here they are.
"""






from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any

from astrovault.cli_args import Arg
from astrovault.cli_command import Command, list_command, show_command, status_command
from astrovault.vocab_operations import PERMISSION_GROUPS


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
