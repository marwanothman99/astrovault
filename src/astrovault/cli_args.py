"""CLI argument declarations: one ``Arg`` spec per flag shape.

Repeated flag
shapes are declared once here so dests cannot drift: a ``--site``
flag always feeds ``site_code``, a ``--date`` always ``on_date``.
Per-entity CLI modules compose these; they never restate a flag.

Why flags are declared, not spelled
-----------------------------------
An argparse flag spelled inline in a command declaration carries
three facts that must agree across the whole surface: the flag
text an operator types, the dest the domain function receives,
and the help wording. Spelled in one place per command, those
facts drift -- one module feeds ``--site`` into ``site`` and
another into ``site_code``, and the domain layer grows adapters
for both. Declaring each shape once here makes the dest part of
the flag's identity: composing ``site_arg()`` is a promise
about the keyword the handler will be called with, checked by
the command-reference guard tests rather than by convention.

Required, optional, and defaulted
---------------------------------
The helpers distinguish three intents that argparse conflates.
A required argument has no default and its absence is a usage
error (exit 2). An optional argument defaults to ``None`` and
the domain decides what absence means -- usually "no filter" on
a list, or "leave unchanged" on an update. A defaulted argument
carries a declared vocabulary default (a quality of ``good``, a
kind of ``primary``) and the payload echoes the effective value,
so a script reading the output never has to know what the
default was. Mixing these up is how a list silently filters or
an update silently resets a field, so the intent is in the
helper's name and signature, not in a comment.

Exact-unit argument pairs
-------------------------
Quantities stored as exact integers are offered in both
spellings -- decimal text for humans (``--magnitude 12.345``)
and integer milli-units for scripts (``--magnitude-milli
12345``) -- declared as a pair so the two dests always arrive
together and the domain's exact parser can refuse the ambiguous
both-spelled case. The CLI never converts: conversion is domain
arithmetic with domain bounds, and a float parsed by argparse
would already have lost the exactness the pair exists to keep.

Help text is documentation
--------------------------
The help strings declared here are what the generated command
reference prints, so they are written for the operator reading
the reference, not as reminders to the developer. A flag whose
help needs a paragraph is a flag whose meaning is not yet
clear; the declaration is where that clarity is forced, once,
for every command composing the flag.

Positional arguments are rare on purpose
----------------------------------------
Almost everything is a named flag, because a command line in a
script or a shell history should read as labelled facts, not
positions to memorise. The few positionals -- a file path, a
code being shown -- are the command's subject, obvious from
the verb. Adding a second positional is a design smell the
declaration review catches.

Choices come from vocabularies
------------------------------
A flag restricted to a vocabulary imports the tuple rather
than restating its words, so a new status or kind becomes
available on the CLI in the same commit that declares it, and
an removed word stops being accepted everywhere at once. The
CLI cannot offer a choice the domain would refuse.

Arg specs are values
-------------------
An argument declaration is an immutable value that can be
composed, reused, and inspected by the command-reference
generator. Nothing registers itself as a side effect of import;
registration happens where the group declares it, in order,
visibly.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from operator import attrgetter
from typing import Any

from astrovault.coordinates import SkyPosition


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


def quantity_pair(decimal_flag: str, exact_flag: str) -> tuple[Arg, Arg]:
    """Decimal-text and exact-integer spellings of one quantity.

    Both dests derive from their flags, so the pair cannot drift:
    ``--distance-mpc`` feeds ``distance_mpc`` and
    ``--distance-mpc-milli`` feeds ``distance_mpc_milli``.
    """
    return opt(decimal_flag), int_arg(exact_flag)


def text_arg(flag: str, *, required: bool = False, dest: str | None = None) -> Arg:
    """A text flag; optional text defaults to empty, never None."""
    if required:
        return req(flag, dest)
    return arg(flag, default="", **({"dest": dest} if dest else {}))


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


# Exact sky-position spellings: decimal degrees text, sexagesimal
# text, or integer micro-arcseconds, one dest set everywhere.
SKY_POSITION_ARGS = (
    opt("--ra-deg", "ra_deg"),
    opt("--dec-deg", "dec_deg"),
    opt("--ra", "ra_sexagesimal"),
    opt("--dec", "dec_sexagesimal"),
    int_arg("--ra-microarcsec", dest="ra_microarcsec"),
    int_arg("--dec-microarcsec", dest="dec_microarcsec"),
)
LIMIT_OFFSET_ARGS = (arg("--limit", type=int, default=100), arg("--offset", type=int, default=0))
PAGE_ARGS = (*LIMIT_OFFSET_ARGS, arg("--search", default=None), arg("--status", default=None))
LIMIT_OFFSET_DERIVED: dict[str, Callable[[argparse.Namespace], Any]] = {
    "limit": attrgetter("limit"),
    "offset": attrgetter("offset"),
}


SKY_POSITION_DESTS = tuple(item.dest for item in SKY_POSITION_ARGS)

# The bulk-ingest flag pair every ingest command declares together:
# partial application and its dry-run rehearsal.
INGEST_FLAG_ARGS = (
    arg("--skip-invalid", action="store_true", dest="skip_invalid"),
    arg("--dry-run", action="store_true", dest="dry_run"),
)


def sky_position_from_args(args: Any) -> SkyPosition:
    """The declared sky-position flags as one domain value object."""
    return SkyPosition(**{dest: getattr(args, dest) for dest in SKY_POSITION_DESTS})


def optional_sky_position_from_args(args: Any) -> SkyPosition | None:
    """A sky position only when at least one spelling was given."""
    if all(getattr(args, dest) is None for dest in SKY_POSITION_DESTS):
        return None
    return sky_position_from_args(args)
