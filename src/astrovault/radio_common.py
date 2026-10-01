"""Shared exact-quantity plumbing for the radio domain modules.

Every radio quantity arrives in two spellings -- decimal text
for humans (``--frequency-mhz 1420.406``) and integer milli-units
for scripts (``--frequency-milli-mhz 1420406``) -- and the pair
must resolve to one exact integer or refuse. That resolution,
the unknown-field refusal for declared field sets, and the
decimal echo fields beside stored integers live here once, so
antennas, observations, and RFI events cannot drift into three
dialects of the same contract. Conversion is domain arithmetic
with domain bounds; nothing here rounds, clamps, or defaults a
quantity the caller did not state, beyond an explicitly passed
``default`` the caller owns.

Why two spellings, kept forever
-------------------------------
Scripts that generate observing blocks compute in integer
milli-units and should never be forced through decimal text,
where a formatting choice could round a frequency. Humans
reading a command line think in megahertz and metres and
should never count zeros in a milli-unit integer. Offering
both, refusing both together, and echoing the decimal beside
the stored integer serves each audience without a conversion
layer that could drift. The bounds travel with the quantity
as one tuple so a call site states the refusal boundary in
the same breath as the field names, and a reviewer checking
a bound against the vocabulary module reads one line.

Echo fields and the authority of integers
-----------------------------------------
Decimal echoes exist for reading, never for computing: a
payload carries ``frequency_mhz`` as text beside
``frequency_milli_mhz`` as the integer every later
calculation uses, so a script that parses the echo and a
script that reads the integer agree exactly, while a human
scanning output sees the familiar unit. Trimming trailing
zeros in the echo is presentation only; the stored value
keeps its full milli-unit precision whether it spells as
``1420.406`` or ``1400``. That split -- integers decide,
decimals describe -- is the same one the rest of the network
keeps for magnitudes, positions, and money, and radio
quantities join it without exception.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from astrovault import validation_numbers as vn
from astrovault.errors import refuse
from astrovault.store import Row

Parser = Callable[[str | int | None, str], int]


def reject_unknown_fields(inputs: Mapping[str, object], allowed: tuple[str, ...]) -> None:
    """Refuse quantity fields outside the declared set, naming them."""
    unknown = sorted(set(inputs) - set(allowed))
    if unknown:
        raise refuse("unknown_quantity_field", f"unknown quantity fields: {', '.join(unknown)}")


def stated(inputs: Mapping[str, object], *names: str) -> bool:
    """Whether any spelling of one quantity was given."""
    return any(inputs.get(name) is not None for name in names)


def milli_quantity(
    inputs: Mapping[str, object],
    text_name: str,
    exact_name: str,
    bounds: tuple[int, int],
    *,
    default: int | None = None,
    parser: Parser = vn.parse_decimal_milli,
) -> int:
    """One milli-unit quantity from its decimal-or-exact spellings."""
    return vn.parse_exact_bounded(
        vn.spelling_text(inputs, text_name),
        vn.spelling_exact(inputs, exact_name),
        parser,
        text_name,
        minimum=bounds[0],
        maximum=bounds[1],
        default=default,
    )


def optional_milli_quantity(
    inputs: Mapping[str, object],
    text_name: str,
    exact_name: str,
    bounds: tuple[int, int],
) -> int | None:
    """The optional twin: neither spelling stated means absent."""
    if not stated(inputs, text_name, exact_name):
        return None
    return milli_quantity(inputs, text_name, exact_name, bounds)


def echo_milli(row: Row, fields: Mapping[str, str]) -> Row:
    """Decimal spellings beside stored milli-integers, in place.

    ``fields`` maps the stored column to its echo label, so
    ``diameter_milli_m`` gains ``diameter_m`` as trimmed decimal
    text while the exact integer stays the authority.
    """
    for column, label in fields.items():
        value = row.get(column)
        row[label] = vn.format_milli(int(value)) if value is not None else None
    return row
