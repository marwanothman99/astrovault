"""Shared exact-quantity plumbing for the adaptive-optics modules.

Every AO quantity that has a human spelling arrives in two forms --
decimal text for humans (``--magnitude 12.345``, ``--power-w 22.5``,
``--strehl-percent 67.38``) and integer units for scripts
(``--magnitude-milli 12345``, ``--power-tenths-w 225``,
``--strehl-bps 6738``) -- and the pair must resolve to one exact
integer or refuse. That resolution, the unknown-field refusal for
declared field sets, minute-aligned window parsing, and the decimal
echo fields beside stored integers live here once, so systems,
performance rows, guide stars, and budgets cannot drift into
several dialects of the same contract. Conversion is domain
arithmetic with domain bounds; nothing here rounds, clamps, or
defaults a quantity the caller did not state, beyond an explicitly
passed ``default`` the caller owns.

Echo fields and the authority of integers
----------------------------------------
Decimal echoes exist for reading, never for computing: a payload
carries ``magnitude`` as text beside ``magnitude_milli`` as the
integer every later calculation uses, so a script that parses the
echo and a script that reads the integer agree exactly, while a
human scanning output sees the familiar unit. Integers decide,
decimals describe -- the same split the rest of the network keeps
for magnitudes, positions, and money.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from astrovault import validation_numbers as vn
from astrovault.errors import refuse
from astrovault.store import Row
from astrovault.validation_dates import format_datetime, parse_time_window

Parser = Callable[[str | int | None, str], int]


def reject_unknown_fields(inputs: Mapping[str, object], allowed: tuple[str, ...]) -> None:
    """Refuse quantity fields outside the declared set, naming them."""
    unknown = sorted(set(inputs) - set(allowed))
    if unknown:
        raise refuse("unknown_quantity_field", f"unknown quantity fields: {', '.join(unknown)}")


def stated(inputs: Mapping[str, object], *names: str) -> bool:
    """Whether any spelling of one quantity was given."""
    return any(inputs.get(name) is not None for name in names)


def scaled_quantity(
    inputs: Mapping[str, object],
    text_name: str,
    exact_name: str,
    bounds: tuple[int, int],
    parser: Parser,
    *,
    default: int | None = None,
) -> int:
    """One scaled quantity from its decimal-or-exact spellings."""
    return vn.parse_exact_bounded(
        vn.spelling_text(inputs, text_name),
        vn.spelling_exact(inputs, exact_name),
        parser,
        text_name,
        minimum=bounds[0],
        maximum=bounds[1],
        default=default,
    )


def optional_scaled_quantity(
    inputs: Mapping[str, object],
    text_name: str,
    exact_name: str,
    bounds: tuple[int, int],
    parser: Parser,
) -> int | None:
    """The optional twin: neither spelling stated means absent."""
    if not stated(inputs, text_name, exact_name):
        return None
    return scaled_quantity(inputs, text_name, exact_name, bounds, parser)


def milli_quantity(
    inputs: Mapping[str, object],
    text_name: str,
    exact_name: str,
    bounds: tuple[int, int],
    *,
    default: int | None = None,
) -> int:
    """One milli-unit quantity (magnitude, seeing) from either spelling."""
    return scaled_quantity(
        inputs, text_name, exact_name, bounds, vn.parse_decimal_milli, default=default
    )


def optional_milli_quantity(
    inputs: Mapping[str, object],
    text_name: str,
    exact_name: str,
    bounds: tuple[int, int],
) -> int | None:
    """Optional milli-unit quantity; unstated means absent."""
    return optional_scaled_quantity(inputs, text_name, exact_name, bounds, vn.parse_decimal_milli)


def format_bps_percent(bps: int) -> str:
    """Basis points as trimmed percent text (6738 -> '67.38')."""
    return vn.format_milli(bps * 10)


def echo_scaled(row: Row, fields: Mapping[str, tuple[str, Callable[[int], str]]]) -> Row:
    """Decimal spellings beside stored scaled integers, in place.

    ``fields`` maps the stored column to its echo label and formatter,
    so ``magnitude_milli`` gains ``magnitude`` as trimmed decimal text
    while the exact integer stays the authority.
    """
    for column, (label, formatter) in fields.items():
        value = row.get(column)
        row[label] = formatter(int(value)) if value is not None else None
    return row


def parse_window(
    starts_at: str, ends_at: str, *, max_minutes: int, noun: str
) -> tuple[str, str, int]:
    """One minute-aligned UTC window as (starts, ends, minutes) text."""
    starts, ends, minutes = parse_time_window(
        starts_at, ends_at, max_minutes=max_minutes, noun=noun
    )
    return format_datetime(starts), format_datetime(ends), minutes


def require_flag(value: object, field: str) -> bool:
    """A stated boolean flag; anything else is refused, never coerced."""
    if not isinstance(value, bool):
        raise refuse("invalid_flag", f"{field} must be true or false")
    return value
