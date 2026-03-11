"""The ``Command`` spec and its declaration factories.

Split from ``cli_common`` at the command seam. A command is
declared once as a :class:`Command` spec -- name, help, arguments,
the domain function, and the permission group strict-actor mode
requires -- and the handler plumbing (mapping the parsed namespace
onto keyword arguments, injecting the actor for mutations, tagging
the result kind) is generated here. Field mapping: by default each
argument's ``dest`` passes to the domain function under the same
name; ``fields`` states only renames, ``omit`` drops dests consumed
by a ``derived`` value, and ``derived`` computes a keyword from the
whole namespace. Identity mappings are never restated at call sites.

Exit codes are part of the contract
----------------------------------
Every command exits 0 on success, 1 on a partial answer or a
typed domain refusal, and 2 on a usage error. The builders
here are where that mapping lives, once: a domain function
raises a typed error or returns a payload whose ``ok`` is
false, and the builder translates. A command that invented its
own exit behaviour would break every script that drives the
CLI, so partial-exit commands declare their condition --
``exit_if`` a field, ``partial_report`` for ``ok`` payloads --
in the declaration, where the command reference can document
it and the guard tests can check the named field exists.

Rendering
---------
Payloads render as JSON for scripts or as text tables for
humans from the same dictionary, so the two audiences never
see different numbers. Paged commands render the page and the
total; row commands render the row; report commands render the
report. The rendering choice is in the builder's name, chosen
at declaration time, not negotiated per invocation beyond the
global format flag.

Handlers are domain functions
----------------------------
A command's handler is the domain function itself, called with
the declared dests as keywords, plus the actor where the
command mutates. There is no adapter layer translating CLI
words into domain words, because the dests were chosen to be
the domain's parameter names from the start. That identity is
what lets the same function serve the CLI, the tests, and any
future surface without a translation table drifting between
them.

Partial exits are declared, not improvised
------------------------------------------
A command that can answer partially declares its condition in
its spec, where the command reference documents it and guard
tests verify the named field. No handler invents an exit code
at runtime; scripts can rely on the declared contract.
"""




from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from astrovault.cli_args import (
    CODE,
    LIMIT_OFFSET_ARGS,
    LIMIT_OFFSET_DERIVED,
    PAGE_ARGS,
    Arg,
    arg,
)
from astrovault.registry_common import Page
from astrovault.store import Store
from astrovault.vocab_operations import PERMISSION_GROUPS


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
        name, help_text, func, (*args, *LIMIT_OFFSET_ARGS), derived=LIMIT_OFFSET_DERIVED, **kwargs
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


def page_from_args(args: argparse.Namespace) -> Page:
    return Page(status=args.status, search=args.search, limit=args.limit, offset=args.offset)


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
        derived=LIMIT_OFFSET_DERIVED,
        kind="rows",
    )


def exit_if(key: str) -> Callable[[Any], int]:
    """Exit 1 when the payload's ``key`` is truthy (a partial answer)."""
    return lambda payload: 1 if payload[key] else 0


def exit_unless(key: str) -> Callable[[Any], int]:
    """Exit 1 when the payload's ``key`` is falsy (a partial answer)."""
    return lambda payload: 0 if payload[key] else 1
