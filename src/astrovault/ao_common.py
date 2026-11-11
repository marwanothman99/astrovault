"""Adaptive-optics-specific quantity helpers.

The scaled-quantity contract itself -- decimal-or-exact spellings,
unknown-field refusal, decimal echoes -- lives in
``exact_quantities``, shared with radio. What remains here is what
only adaptive optics states: Strehl basis points echoed as percent
text, minute-aligned session/propagation/avoidance windows with
their caps, and the stated-boolean refusal for loop-closed, where
coercing a truthy string would silently invent a loop state the
operator never declared.

What stayed domain-specific, and why
-----------------------------------
Percent formatting from basis points, session window parsing, and
the loop-closed flag check are adaptive-optics concerns: no other
domain states Strehl, and no other domain's windows carry a session
duration cap. Keeping them here rather than in the shared exact-
quantities module keeps the shared contract small enough to audit
in one reading. The split rule is simple: if a second domain would
state the quantity the same way, it belongs in the shared module;
if the spelling is this domain's own, it stays.

The flag is a boolean at the boundary, an integer in storage
------------------------------------------------------------
Loop-closed is stated as a boolean, stored as 0 or 1, and reported
as a boolean again. The storage form is SQLite's; the boundary form
is the operator's. Converting in exactly one helper keeps a stray
integer 2 -- truthy, storable, meaningless -- from entering through
any path, and keeps every report's JSON honest about the type.

Window parsing states its noun
-----------------------------
The shared window parser takes the noun of the thing being declared
-- session, propagation, avoidance window -- so a refusal reads in
the operator's vocabulary instead of generic window language. Error
messages that name the record being created are the difference
between a correction and a support question.

Percent echoes trim trailing zeroes
-----------------------------------
A Strehl of 6000 basis points echoes as "60", not "60.00", matching
how operators write it, while 6050 echoes as "60.5" and 6055 as
"60.55". The echo is exact at every resolution; trimming only
removes zeroes that carry no information.

Flag validation refuses truthy non-booleans
------------------------------------------
An integer 1 or the string "yes" for loop-closed is refused rather
than coerced, because coercion hides which interface produced the
value and whether it meant what it said.

Session windows cap at one day
-----------------------------
The cap refuses the end date typed a month late before it can
swallow a month of rows into one aggregate.

Basis-point formatting is exact
-------------------------------
Two decimal places of percent are one basis point, so the echo
never rounds.
"""

from __future__ import annotations

from astrovault import validation_numbers as vn
from astrovault.errors import refuse
from astrovault.validation_dates import format_datetime, parse_time_window


def format_bps_percent(bps: int) -> str:
    """Basis points as trimmed percent text (6738 -> '67.38')."""
    return vn.format_milli(bps * 10)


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
