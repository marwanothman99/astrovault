"""Shared exact-quantity plumbing for scaled-integer domains.

Radio frequencies, AO magnitudes, laser powers, Strehl ratios, and
seeing all share one contract: a quantity arrives in two spellings
-- decimal text for humans (``--frequency-mhz 1420.406``,
``--magnitude 12.345``, ``--power-w 22.5``) and integer scaled units
for scripts (``--frequency-milli-mhz 1420406``,
``--magnitude-milli 12345``, ``--power-tenths-w 225``) -- and the
pair must resolve to one exact integer or refuse. That resolution,
the unknown-field refusal for declared field sets, and the decimal
echo fields beside stored integers live here once, so domains
cannot drift into dialects of the same contract. Conversion is
domain arithmetic with domain bounds; nothing here rounds, clamps,
or defaults a quantity the caller did not state, beyond an
explicitly passed ``default`` the caller owns.

Why two spellings, kept forever
-------------------------------
Scripts that generate observing blocks compute in integer scaled
units and should never be forced through decimal text, where a
formatting choice could round a frequency or a magnitude. Humans
reading a command line think in megahertz, magnitudes, and watts
and should never count zeros in a milli-unit integer. Offering
both, refusing both together, and echoing the decimal beside the
stored integer serves each audience without a conversion layer
that could drift. The bounds travel with the quantity as one tuple
so a call site states the refusal boundary in the same breath as
the field names, and a reviewer checking a bound against the
vocabulary module reads one line.

Echo fields and the authority of integers
----------------------------------------
Decimal echoes exist for reading, never for computing: a payload
carries ``frequency_mhz`` as text beside ``frequency_milli_mhz``
as the integer every later calculation uses, so a script that
parses the echo and a script that reads the integer agree exactly,
while a human scanning output sees the familiar unit. Trimming
trailing zeros in the echo is presentation only; the stored value
keeps its full scaled precision whether it spells as ``1420.406``
or ``1400``. That split -- integers decide, decimals describe --
is the same one the rest of the network keeps for magnitudes,
positions, and money.

Scales are parsers, not types
-----------------------------
The scale of a quantity is stated by the parser a call site passes
-- milli, tenths, percent-to-basis-points -- not by a wrapper type.
A quantity's unit lives in its field names and its vocabulary
bounds; the plumbing only guarantees exactness. That keeps one
implementation for every scale the network uses, and a new scale
is a new parser in ``validation_numbers``, not a new copy of this
module with the factor changed.

Why this module exists
----------------------
Radio and adaptive optics both accept quantities in a decimal
spelling for humans and an exact integer spelling for scripts, and
both refuse the two spellings stated together. When the second
domain arrived, copying the helpers would have created two
implementations of one contract, free to drift apart on exactly the
edge cases -- ambiguous statements, unknown fields, bound messages
-- where consistency is the point. The helpers therefore live here,
domain-neutral, and each domain keeps only what is genuinely its
own: radio its band edges, adaptive optics its percent formatting
and window parsing.

The contract in one paragraph
-----------------------------
A quantity is stated in at most one spelling; the decimal spelling
is parsed exactly, never through binary floating point; the exact
spelling is an integer in the stored unit; bounds are checked in
the stored unit so both spellings face identical limits; and an
unknown field is refused by name rather than ignored, because a
misspelled field silently dropped would record a default the
operator never stated. Every domain that adopts these helpers
inherits those five properties, and the tests for them live with
the domains that exercise them.

Echoes never replace the integer
-------------------------------
Payloads carry the decimal echo beside the exact integer, never
instead of it. A consumer that reads only the echo gets a string it
must parse; a consumer that reads the integer gets the stored truth
with its unit in the field name. Replacing the integer with a
formatted decimal would make every downstream computation re-parse
text and re-decide rounding, which is how exact registries quietly
become approximate ones.

Bounds messages name the stored unit
-----------------------------------
When a quantity is refused as out of range, the message states the
bounds in the stored exact unit, because that is the unit both
spellings were converted to before checking. An operator who typed
a decimal can see the exact limit their statement crossed, without
guessing which spelling the checker used.

Unknown fields are refused by name
----------------------------------
A misspelled quantity field is refused naming the field, rather
than ignored with a default recorded in its place. Silent defaults
are how a stated 22.5 W becomes a recorded 20 W with nobody able
to say when; a loud refusal at statement time costs one retype.

Defaults are stated by the caller, never invented here
------------------------------------------------------
The shared helpers apply a default only when the domain passes
one, as the sodium wavelength default is passed. A helper that
invented defaults would hide domain decisions in plumbing.

Echo formatting is shared with the numeric vocabulary
----------------------------------------------------
Decimal echoes use the same formatters as every other domain, so a
magnitude, a frequency, and a laser power all trim and pad by one
set of rules across the registry.

Stated means present and not None
---------------------------------
An explicit None is absence, matching how partial updates state
only the fields they change.

Ambiguous spellings are refused
-------------------------------
Decimal and exact forms stated together cannot both be honoured.

One contract, two domains
-------------------------
Radio and adaptive optics share these helpers so their quantity
spellings cannot drift apart.

Defaults arrive from the caller, as the sodium wavelength does,
never invented inside the shared plumbing where a domain decision
would hide from review.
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
    parser: Parser = vn.parse_decimal_milli,
) -> int:
    """One milli-unit quantity from its decimal-or-exact spellings.

    ``parser`` overrides the scale for quantities stated in tenths
    beside milli-unit siblings, as RFI strength is.
    """
    return scaled_quantity(inputs, text_name, exact_name, bounds, parser, default=default)


def optional_milli_quantity(
    inputs: Mapping[str, object],
    text_name: str,
    exact_name: str,
    bounds: tuple[int, int],
) -> int | None:
    """The optional milli-unit twin: unstated means absent."""
    return optional_scaled_quantity(inputs, text_name, exact_name, bounds, vn.parse_decimal_milli)


def echo_scaled(row: Row, fields: Mapping[str, tuple[str, Callable[[int], str]]]) -> Row:
    """Decimal spellings beside stored scaled integers, in place.

    ``fields`` maps the stored column to its echo label and
    formatter, so ``magnitude_milli`` gains ``magnitude`` as trimmed
    decimal text while the exact integer stays the authority.
    """
    for column, (label, formatter) in fields.items():
        value = row.get(column)
        row[label] = formatter(int(value)) if value is not None else None
    return row


def echo_milli(row: Row, fields: Mapping[str, str]) -> Row:
    """Decimal spellings beside stored milli-integers, in place."""
    return echo_scaled(row, {column: (label, vn.format_milli) for column, label in fields.items()})


def format_bps_percent(bps: int) -> str:
    """Basis points as trimmed percent text (6738 -> '67.38')."""
    return vn.format_milli(bps * 10)
