"""Shared spectroscopy checks: spectrographs, wavelengths, pixels.

Lamps, wavelength solutions, features, and radial velocities all
attach to an instrument that must actually be a spectrograph and
must not be retired; stating that rule once keeps the refusal
codes identical whichever subsystem an operator touches first.
Wavelength and pixel quantities accept decimal text (angstrom,
pixels) or exact integer milli-units, the house exact-unit shape:
both spellings at once is ambiguous and refused, a value finer
than a milli-unit is refused rather than rounded.

Shared spectroscopy rules
-------------------------
The spectrograph check lives here because four domains need
the identical refusal: lamps, solutions, features, and radial
velocities all calibrate or measure through a spectrograph,
and a camera named in any of them is the same mistake.  One
helper means the error code, the retired-instrument rule,
and the wording cannot drift between callers.

Parsers accept both spellings of every quantity -- decimal
angstrom for humans, integer milli-angstrom for scripts --
and refuse the ambiguous middle.  A bare integer where a
decimal is expected is read as milli-units only when the
flag name says so; the parser never guesses which scale a
number arrived in, because a factor-of-thousand error in a
wavelength is exactly the kind that survives review.

Parent-filter validation follows the house rule that naming
a nonexistent target is not-found, not an empty list.  An
empty spectrum and a typo'd target code look identical in a
list payload, and only one of them is safe to act on.

Why these helpers are shared
----------------------------
Duplicated validation is how domains drift.  If lamps
refused a retired spectrograph but features accepted one,
the same instrument would be dead for calibration and alive
for measurement, and the inconsistency would surface as a
mystery months later.  One spectrograph check, one window
validator, one parent-filter rule: the refusal an operator
learns in one command is the refusal they meet in all of
them, with the same error code for scripts to match on.

The wavelength parser refuses more than four decimal places
rather than rounding them.  A value stated to a ten-thousandth
of an angstrom claims precision the milli-angstrom storage
cannot keep, and silently rounding it would store a
different wavelength than the operator typed.  Refusal makes
the operator choose the rounding; acceptance would choose
for them and hide the choice.

Pixel positions follow the same rule at milli-pixel
precision.  Centroiding software reports fractional pixels,
and a tenth of a pixel at a dispersion of one angstrom per
pixel is a hundred milli-angstrom of wavelength -- far too
large to round away.  Milli-pixel storage keeps centroid
precision through the fit without floating point anywhere
in the chain.

None of these helpers touches the audit trail.  They
validate and parse; the calling domain decides what mutation
to record.  Keeping audit writes in the domain modules means
each action name describes a domain event -- a lamp struck,
a solution activated -- rather than a helper having run.

Error-code stability
--------------------
The refusal codes raised through these helpers --
instrument_not_spectrograph, instrument_retired, and the
parser's unit errors -- are part of the scripting contract.
Renaming one is a breaking change wearing a refactor's
clothes, so new refusals get new codes and old codes keep
their meanings.  Messages may be reworded freely; they are
for the human at the terminal.  Codes are for the script
that decides whether to page someone, and they change only
with a changelog entry saying so.
"""

from __future__ import annotations

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_spectroscopy as vs
from astrovault.instruments import require_instrument_kind
from astrovault.store import Row, Store


def require_spectrograph(store: Store, instrument_code: str, takes: str) -> Row:
    """Fetch an instrument and refuse non-spectrographs and retired ones."""
    return require_instrument_kind(
        store,
        instrument_code,
        ("spectrograph",),
        refusal_code="instrument_not_spectrograph",
        kind_words="a spectrograph",
        takes=takes,
    )


def parse_wavelength(
    angstrom: str | int | None,
    milli_angstrom: int | None,
    field: str = "wavelength_angstrom",
    *,
    default: int | None = None,
) -> int:
    """One wavelength as decimal angstrom or integer milli-angstrom."""
    return vn.parse_exact_bounded(
        angstrom,
        milli_angstrom,
        vn.parse_decimal_milli,
        field,
        minimum=vs.MIN_WAVELENGTH_MILLI_ANGSTROM,
        maximum=vs.MAX_WAVELENGTH_MILLI_ANGSTROM,
        default=default,
    )


def optional_wavelength(
    angstrom: str | int | None,
    milli_angstrom: int | None,
    field: str = "wavelength_angstrom",
) -> int | None:
    """An optional wavelength; neither spelling means not given."""
    if angstrom is None and milli_angstrom is None:
        return None
    return parse_wavelength(angstrom, milli_angstrom, field)


def parse_pixel(
    pixels: str | int | None,
    pixel_milli: int | None,
    field: str = "pixel",
    *,
    default: int | None = None,
) -> int:
    """One pixel position as decimal pixels or integer milli-pixels."""
    return vn.parse_exact_bounded(
        pixels,
        pixel_milli,
        vn.parse_decimal_milli,
        field,
        minimum=vs.MIN_PIXEL_MILLI,
        maximum=vs.MAX_PIXEL_MILLI,
        default=default,
    )


def wavelength_window(minimum: int | None, maximum: int | None) -> tuple[int | None, int | None]:
    """Validate an inclusive milli-angstrom list window."""
    return (
        vn.optional_int(
            minimum,
            "min_wavelength_milli_angstrom",
            minimum=vs.MIN_WAVELENGTH_MILLI_ANGSTROM,
            maximum=vs.MAX_WAVELENGTH_MILLI_ANGSTROM,
        ),
        vn.optional_int(
            maximum,
            "max_wavelength_milli_angstrom",
            minimum=vs.MIN_WAVELENGTH_MILLI_ANGSTROM,
            maximum=vs.MAX_WAVELENGTH_MILLI_ANGSTROM,
        ),
    )


def fetch_optional_parent(
    store: Store, code: str | None, field: str, table: str, label: str
) -> str | None:
    """Validate an optional parent filter and require it to exist.

    A named target/product/instrument filter that does not exist
    is not-found, never an empty list that looks like a quiet
    spectrum; an absent filter stays absent.
    """
    validated = vt.optional_code(code, field)
    if validated is not None:
        store.fetch(table, validated, label)
    return validated


def fetch_optional_parents(
    store: Store, specs: tuple[tuple[str | None, str, str, str], ...]
) -> tuple[str | None, ...]:
    """Several optional parent filters, each required to exist if named."""
    return tuple(fetch_optional_parent(store, *spec) for spec in specs)


def fetch_target_instrument_filters(
    store: Store, target_code: str | None, instrument_code: str | None
) -> tuple[str | None, str | None]:
    """The target/instrument list-filter pair, named parents required."""
    target, instrument = fetch_optional_parents(
        store,
        (
            (target_code, "target_code", "targets", "target"),
            (instrument_code, "instrument_code", "instruments", "instrument"),
        ),
    )
    return target, instrument
