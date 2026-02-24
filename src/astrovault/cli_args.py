"""CLI argument declarations: one ``Arg`` spec per flag shape.

Split from ``cli_common`` at the argument seam. Repeated flag
shapes are declared once here so dests cannot drift: a ``--site``
flag always feeds ``site_code``, a ``--date`` always ``on_date``.
Per-entity CLI modules compose these; they never restate a flag.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from operator import attrgetter
from typing import Any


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


LIMIT_OFFSET_ARGS = (arg("--limit", type=int, default=100), arg("--offset", type=int, default=0))
PAGE_ARGS = (*LIMIT_OFFSET_ARGS, arg("--search", default=None), arg("--status", default=None))
LIMIT_OFFSET_DERIVED: dict[str, Callable[[argparse.Namespace], Any]] = {
    "limit": attrgetter("limit"),
    "offset": attrgetter("offset"),
}
