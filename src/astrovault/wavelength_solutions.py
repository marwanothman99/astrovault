"""Wavelength solutions: stored polynomials and atomic activation.

A solution calibrates one spectrograph in one configuration (or
configuration-less, for a fixed-format instrument). Coefficients
are immutable after creation — a better fit is a new solution —
so a spectrum reduced under a superseded solution can always be
reproduced from the stored polynomial and its fit matches.
Activation is the atomic swap instrument configurations use:
the incumbent active solution for the same instrument and
configuration supersedes in the same transaction, backstopped
by the partial unique index in migration 23, so there is never
a moment with two active solutions or (after a successful
activation) none. A superseded solution may be re-activated to
roll back a bad calibration.

Fitting resolves each match against the lamp-line catalogue
when it cites a line id: the wavelength and species are
snapshotted into the match row, so later catalogue corrections
do not rewrite what the fit was made from. A cited line must
belong to the lamp's type when a lamp is named — fitting a neon
arc against argon lines is the classic misidentification, and
the check is cheap. The configuration, when named, must be a
spectroscopy configuration of the same instrument.

Lifecycle reasoning
-------------------
A solution is born a draft, earns activation, and is
superseded by its successor.  The three states are the whole
vocabulary because each answers a different operator
question: what am I still checking, what is the pipeline
using tonight, and what did last month's reduction use.
Deleting a superseded solution would orphan the spectra
calibrated with it, so there is no delete path at all.

Activation is atomic per instrument and configuration
because the failure it prevents is silent.  Two active
solutions for one setup would make "the" wavelength of a
pixel depend on which row a query happened to return first,
and the resulting spectra would disagree without either
being wrong on its own terms.  The partial unique index
makes that state unrepresentable rather than merely unlikely.

Coefficients are immutable for the same reason reference
lines are.  A solution code cited in a reduction log must
mean one polynomial for all time; correcting a coefficient
means fitting a new solution and activating it, which leaves
both the mistake and its correction in the record.  Notes
stay editable because commentary is not calibration.

Manual creation exists because solutions arrive from outside:
a vendor pipeline, a collaborator's reduction, a legacy file
whose matches are lost.  Importing one as a draft with stated
coefficients and honest zero line count keeps the provenance
visible instead of fabricating matches to satisfy the fitter.

What activation does and does not promise
-----------------------------------------
Activating a solution promises that subsequent lookups for
that instrument and configuration return it, and that the
previous incumbent is superseded in the same transaction.
It does not promise the solution is good.  A draft with an
RMS of two angstrom can be activated by an operator who
knows the night is desperate; the record shows who did it
and what the residuals were, which is the honest version of
that decision.  Quality gates belong to site policy, and
site policy changes faster than schema.

Rollback is re-activation, not an undo command.  The
superseded solution still holds its coefficients, matches,
and residuals, so returning to it is the same audited act as
moving forward, and the audit trail shows the oscillation if
a site flip-flops during a bad night.  An undo that erased
the forward activation would make the spectra taken under
it unexplainable.

The configuration-less slot matters more than it looks.
Quick-look reductions often run without a formal
configuration record, and forcing operators to invent one
would pollute the configuration registry with placeholders.
A bare solution calibrates the instrument as such; a
configured solution calibrates one setup of it; both can be
active because they answer different questions, and the
lookup key says which question was asked.

Endpoint wavelengths are reported beside the coefficients
because nobody sanity-checks nano-units by eye.  A solution
claiming 4000 to 8160 angstrom across the detector can be
compared with the grating setting in one glance; the same
claim as four integers with fifteen digits cannot.  The
mid-range dispersion serves the same purpose for resolution
estimates made at the telescope.

Importing an external solution
-----------------------------
Manual creation asks for coefficients, degree, and pixel
range, and optionally the RMS and line count the external
pipeline reported.  Those quality figures are stored as
stated, with the line count distinguishing an imported
claim from a local fit: a solution with matches in the
match table was fitted here, and one without was not.
Nothing in the payload pretends otherwise, and drift
comparison works the same for both, which is the point of
importing -- the external calibration can be checked
against the incumbent before it is trusted.

The lamp link on a manual solution is provenance, not a
requirement.  A vendor solution may not name the lamp;
forcing a guess would corrupt the record.  When the lamp
is named it must belong to the instrument, because that
combination, if wrong, is wrong in a way worth refusing.

Concurrency note
----------------
Two operators activating different solutions for the same
setup at the same moment cannot both win: the transaction
and the partial unique index serialise them, and the loser
supersedes the winner or is refused, never coexists with
it.  The audit trail then shows both acts in order, which
is the correct record of a contested night.  No locking
protocol is exposed to callers, because the invariant is
the database's to keep, not the caller's to remember.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_spectroscopy as vocab
from astrovault import wave_fit
from astrovault.config_activation import fetch_config_for_instrument
from astrovault.errors import conflict, missing, refuse, state
from astrovault.registry_shapes import inserter, read_shapes, status_setter
from astrovault.spectroscopy_common import require_spectrograph
from astrovault.store import Row, Store


def coefficients_of(row: Row) -> wave_fit.Coefficients:
    """The stored nano-unit coefficients as a four-tuple."""
    return (
        int(row["coeff0_nano"]),
        int(row["coeff1_nano"]),
        int(row["coeff2_nano"]),
        int(row["coeff3_nano"]),
    )


def enrich_solution(row: Row) -> Row:
    """Endpoint wavelengths and mid-range dispersion beside the coefficients."""
    coefficients = coefficients_of(row)
    low = wave_fit.evaluate(coefficients, int(row["pixel_min_milli"]))
    high = wave_fit.evaluate(coefficients, int(row["pixel_max_milli"]))
    midpoint = (int(row["pixel_min_milli"]) + int(row["pixel_max_milli"])) // 2
    row["coefficients_nano"] = list(coefficients)
    row["wavelength_min_milli_angstrom"] = vn.round_half_even_fraction(low)
    row["wavelength_max_milli_angstrom"] = vn.round_half_even_fraction(high)
    row["wavelength_min_angstrom"] = vn.format_milli(row["wavelength_min_milli_angstrom"])
    row["wavelength_max_angstrom"] = vn.format_milli(row["wavelength_max_milli_angstrom"])
    row["dispersion_milli_angstrom_per_pixel"] = vn.round_half_even_fraction(
        wave_fit.derivative(coefficients, midpoint)
    )
    row["direction"] = (
        "increasing"
        if wave_fit.monotonic_direction(
            coefficients, int(row["pixel_min_milli"]), int(row["pixel_max_milli"])
        )
        > 0
        else "decreasing"
    )
    return row


_insert = inserter("wavelength_solutions", "wavesol", enrich=enrich_solution)
_get_solution, _list_solutions = read_shapes(
    "wavelength_solutions",
    "wavesol",
    vocab.SOLUTION_STATUSES,
    ("code", "notes"),
    enrich=enrich_solution,
    filters=(("instrument_code", None), ("config_code", None)),
    parent=("instrument_code", "instruments", "instrument"),
)
_set_status = status_setter(
    "wavelength_solutions",
    "wavesol",
    vocab.SOLUTION_STATUSES,
    vocab.SOLUTION_TRANSITIONS,
    enrich=enrich_solution,
)


def validate_setup(
    store: Store, instrument_code: str, config_code: str | None, lamp_code: str | None
) -> None:
    """Spectrograph, spectroscopy config, and lamp all agree."""
    require_spectrograph(store, instrument_code, "wavelength solutions")
    if config_code is not None:
        config = fetch_config_for_instrument(store, config_code, instrument_code)
        if config["kind"] != "spectroscopy":
            raise state(
                "config_not_spectroscopy",
                f"config {config_code} is a {config['kind']} config; "
                "wavelength solutions need a spectroscopy config",
            )
    if lamp_code is not None:
        lamp = store.fetch("arc_lamps", lamp_code, "lamp")
        if lamp["instrument_code"] != instrument_code:
            raise conflict(
                "lamp_instrument_mismatch",
                f"lamp {lamp_code} belongs to instrument {lamp['instrument_code']}, "
                f"not {instrument_code}",
            )


def validate_polynomial(
    degree: int, coefficients: wave_fit.Coefficients, pixel_min_milli: int, pixel_max_milli: int
) -> None:
    """Degree/coefficient agreement, monotonicity, wavelength bounds."""
    for index in range(degree + 1, 4):
        if coefficients[index] != 0:
            raise refuse(
                "coefficient_degree_mismatch",
                f"coeff{index}_nano must be 0 for a degree-{degree} solution",
            )
    if coefficients[degree] == 0:
        raise refuse(
            "coefficient_degree_mismatch",
            f"coeff{degree}_nano must be non-zero for a degree-{degree} solution",
        )
    if pixel_max_milli <= pixel_min_milli:
        raise refuse("invalid_pixel_range", "pixel_max must exceed pixel_min")
    if wave_fit.monotonic_direction(coefficients, pixel_min_milli, pixel_max_milli) == 0:
        raise state(
            "solution_not_monotonic",
            "the polynomial is not monotonic over the stated pixel range",
        )
    for pixel in (pixel_min_milli, pixel_max_milli):
        wavelength = wave_fit.evaluate(coefficients, pixel)
        if (
            not vocab.MIN_WAVELENGTH_MILLI_ANGSTROM
            <= wavelength
            <= vocab.MAX_WAVELENGTH_MILLI_ANGSTROM
        ):
            raise state(
                "solution_out_of_bounds",
                "the polynomial leaves the declared wavelength bounds " "over its pixel range",
            )


def solution_values(
    identity: tuple[str, str, str, str | None, str | None, int],
    *,
    coefficients: wave_fit.Coefficients,
    pixel_min_milli: int,
    pixel_max_milli: int,
    rms_milli_angstrom: int,
    max_residual_milli_angstrom: int,
    line_count: int,
    notes: str,
) -> dict[str, object]:
    _actor, code, instrument_code, config_code, lamp_code, degree = identity
    return rc.coded_values(
        code,
        status="draft",
        instrument_code=instrument_code,
        config_code=config_code,
        lamp_code=lamp_code,
        degree=degree,
        coeff0_nano=coefficients[0],
        coeff1_nano=coefficients[1],
        coeff2_nano=coefficients[2],
        coeff3_nano=coefficients[3],
        pixel_min_milli=pixel_min_milli,
        pixel_max_milli=pixel_max_milli,
        rms_milli_angstrom=rms_milli_angstrom,
        max_residual_milli_angstrom=max_residual_milli_angstrom,
        line_count=line_count,
        notes=vt.optional_text(notes, "notes"),
    )


def validate_solution_identity(
    actor: str,
    code: str,
    instrument_code: str,
    config_code: str | None,
    lamp_code: str | None,
    degree: int,
) -> tuple[str, str, str, str | None, str | None, int]:
    """Actor/code/instrument/config/lamp/degree, validated once.

    Manual creation and fitting state the same identity; keeping
    the validation in one place means a degree bound or code rule
    cannot drift between the imported and fitted paths.
    """
    actor, code = vt.require_actor_code(actor, code)
    return (
        actor,
        code,
        vt.require_code(instrument_code, "instrument_code"),
        vt.optional_code(config_code, "config_code"),
        vt.optional_code(lamp_code, "lamp_code"),
        vn.require_int(degree, "degree", minimum=vocab.MIN_DEGREE, maximum=vocab.MAX_DEGREE),
    )


def _coefficient(value: int, field: str) -> int:
    return vn.require_int(value, field, minimum=-vocab.MAX_COEFF_NANO, maximum=vocab.MAX_COEFF_NANO)


def create_solution(
    store: Store,
    *,
    actor: str,
    code: str,
    instrument_code: str,
    config_code: str | None = None,
    lamp_code: str | None = None,
    degree: int,
    coeff0_nano: int,
    coeff1_nano: int = 0,
    coeff2_nano: int = 0,
    coeff3_nano: int = 0,
    pixel_min_milli: int,
    pixel_max_milli: int,
    rms_milli_angstrom: int = 0,
    max_residual_milli_angstrom: int = 0,
    line_count: int = 0,
    notes: str = "",
) -> Row:
    """Record an imported/manual solution as a draft, audited.

    Coefficients are integer nano-units of a milli-angstrom
    (wavelength_mA = sum(coeff_nano[i] * pixel**i) / 1e9). The
    polynomial must be monotonic over its pixel range and stay
    inside the declared wavelength bounds at both ends.
    """
    actor, code, instrument_code, config_code, lamp_code, degree = validate_solution_identity(
        actor, code, instrument_code, config_code, lamp_code, degree
    )
    coefficients = (
        _coefficient(coeff0_nano, "coeff0_nano"),
        _coefficient(coeff1_nano, "coeff1_nano"),
        _coefficient(coeff2_nano, "coeff2_nano"),
        _coefficient(coeff3_nano, "coeff3_nano"),
    )
    pixel_min_milli = vn.require_int(
        pixel_min_milli,
        "pixel_min_milli",
        minimum=vocab.MIN_PIXEL_MILLI,
        maximum=vocab.MAX_PIXEL_MILLI,
    )
    pixel_max_milli = vn.require_int(
        pixel_max_milli,
        "pixel_max_milli",
        minimum=vocab.MIN_PIXEL_MILLI,
        maximum=vocab.MAX_PIXEL_MILLI,
    )
    validate_polynomial(degree, coefficients, pixel_min_milli, pixel_max_milli)
    identity = (actor, code, instrument_code, config_code, lamp_code, degree)
    values = solution_values(
        identity,
        coefficients=coefficients,
        pixel_min_milli=pixel_min_milli,
        pixel_max_milli=pixel_max_milli,
        rms_milli_angstrom=vn.require_int(
            rms_milli_angstrom,
            "rms_milli_angstrom",
            minimum=0,
            maximum=vocab.MAX_RMS_MILLI_ANGSTROM,
        ),
        max_residual_milli_angstrom=vn.require_int(
            max_residual_milli_angstrom,
            "max_residual_milli_angstrom",
            minimum=0,
            maximum=vocab.MAX_RMS_MILLI_ANGSTROM,
        ),
        line_count=vn.require_int(
            line_count, "line_count", minimum=0, maximum=vocab.MAX_FIT_MATCHES
        ),
        notes=notes,
    )
    with store.transaction():
        validate_setup(store, instrument_code, config_code, lamp_code)
        return _insert(
            store, values, actor, instrument=instrument_code, config=config_code, degree=degree
        )


def get_solution(store: Store, code: str) -> Row:
    """One solution with endpoint wavelengths and dispersion."""
    return _get_solution(store, code)


def list_solutions(
    store: Store, page: rc.Page | None = None, **filters: object
) -> tuple[list[Row], int]:
    """Paged solutions, filterable by instrument and configuration."""
    return _list_solutions(store, page, **filters)


def update_solution(store: Store, *, actor: str, code: str, notes: str | None = None) -> Row:
    """Amend notes only; coefficients are immutable by design."""
    actor, code = vt.require_actor_code(actor, code)
    changes: dict[str, object] = {}
    rc.add_notes_change(changes, notes)
    rc.require_changes(changes)
    with store.transaction():
        store.fetch("wavelength_solutions", code, "wavesol")
        row = rc.apply_update(
            store,
            actor,
            code,
            changes,
            "wavesol.update",
            {"fields": sorted(changes)},
            table="wavelength_solutions",
            label="wavesol",
        )
        return enrich_solution(row)


def activate_solution(store: Store, *, actor: str, code: str) -> Row:
    """Activate a draft/superseded solution, superseding the incumbent.

    The swap is one transaction; the returned row names the
    superseded incumbent (or null when there was none).
    """
    actor, code = vt.require_actor_code(actor, code)
    with store.transaction():
        solution = store.fetch("wavelength_solutions", code, "wavesol")
        if solution["status"] == "active":
            raise state("already_in_state", f"wavesol {code} is already active")
        incumbent = store.query_one(
            "SELECT code FROM wavelength_solutions WHERE instrument_code = ? "
            "AND COALESCE(config_code, '') = COALESCE(?, '') "
            "AND status = 'active' AND code != ?",
            (solution["instrument_code"], solution["config_code"], code),
        )
        superseded_code = str(incumbent["code"]) if incumbent else None
        if superseded_code is not None:
            rc.update_row(store, "wavelength_solutions", superseded_code, {"status": "superseded"})
            store.audit_action(
                actor,
                "wavesol.supersede",
                superseded_code,
                {"reason": "superseded", "by": code},
            )
        rc.update_row(store, "wavelength_solutions", code, {"status": "active"})
        store.audit_action(
            actor,
            "wavesol.activate",
            code,
            instrument=solution["instrument_code"],
            config=solution["config_code"],
            superseded=superseded_code,
        )
        row = enrich_solution(store.fetch("wavelength_solutions", code, "wavesol"))
        row["superseded_code"] = superseded_code
        return row


def set_solution_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    """Lifecycle move; ``active`` routes through atomic activation."""
    status = vt.require_choice(status, vocab.SOLUTION_STATUSES, "status")
    if status == "active":
        return activate_solution(store, actor=actor, code=code)
    return _set_status(store, actor=actor, code=code, status=status)


def active_solution(store: Store, *, instrument_code: str, config_code: str | None = None) -> Row:
    """The active solution for an instrument/configuration, or NotFound."""
    instrument_code = vt.require_code(instrument_code, "instrument_code")
    config_code = vt.optional_code(config_code, "config_code")
    store.fetch("instruments", instrument_code, "instrument")
    row = store.query_one(
        "SELECT * FROM wavelength_solutions WHERE instrument_code = ? "
        "AND COALESCE(config_code, '') = COALESCE(?, '') AND status = 'active'",
        (instrument_code, config_code),
    )
    if row is None:
        raise missing(
            "active_solution_not_found",
            f"no active wavelength solution for instrument {instrument_code}"
            + (f" config {config_code}" if config_code else ""),
        )
    return enrich_solution(row)
