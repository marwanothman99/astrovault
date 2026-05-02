"""Fitting wavelength solutions from arc-line matches.

Match inputs arrive as ``PIXEL_MILLI:WAVELENGTH_MILLI`` or
``PIXEL_MILLI@LINE_ID`` text specs (the CLI shape), as
``(pixel_milli, wavelength_milli_angstrom)`` tuples, or as
mappings for scripted callers. A cited catalogue line snapshots
its wavelength and species into the stored match row, and must
belong to the named lamp's type — fitting a neon arc against
argon lines is the classic misidentification. The fit itself is
exact rational least squares in ``wave_fit``; this module owns
resolution, storage, and audit.

Match provenance
----------------
Every match row remembers where its wavelength came from.  A
cited catalogue line snapshots the species beside the line
identifier, so a later custom-line correction cannot rewrite
what the fit believed, and the deletion guard on cited lines
keeps the citation resolvable.  A bare pixel/wavelength pair
is equally welcome and equally labelled: it is the operator's
assertion, stored as asserted.

Duplicate matches are refused rather than averaged.  The
same pixel claimed for two wavelengths is a misidentification
waiting to bend the fit, and the same pair entered twice
would double-weight one line without saying so.  Least
squares already has opinions about weight; the input should
not smuggle in more.

There is no outlier rejection, and that is a stance, not an
omission.  Sigma clipping a twelve-line fit can remove the
one line that was correctly identified in a crowded region
and keep eleven consistent mistakes.  The residuals are
reported per match precisely so a human who knows the atlas
makes that call, refits without the suspect line, and leaves
both attempts in the audit trail.

Reading residuals like an operator
---------------------------------
A healthy fit shows residuals scattered around zero with no
trend against pixel.  A slope in the residuals means the
degree is too low or a line at one end is misidentified; a
single large residual among small ones points at that line,
not at the polynomial.  The match listing preserves pixel
order so those patterns are visible without exporting to a
plotting tool, and each row carries its species snapshot so
the suspect line can be checked against the atlas by name.

Exact fits deserve suspicion rather than celebration.  When
the match count equals the coefficient count, the polynomial
threads every point and the RMS is zero by construction, not
by quality.  The payload flags that case so a zero RMS is
read correctly: it certifies arithmetic, not calibration.
Two or three matches beyond the minimum are what turn a fit
into evidence.

Cited lines and bare pairs can mix in one fit.  A night
where most lines come from the catalogue but one strong
feature is identified from a printed atlas is normal work;
the bare pair records the operator's wavelength assertion,
and the cited rows record theirs.  What the fit will not
accept is a cited line from a different lamp type than the
lamp named, because that combination means the wrong arc
frame or the wrong lamp record, and either way the fit
would calibrate against light that was never taken.

Match count is capped at five hundred.  Beyond that the
exact fractions grow without improving the calibration, and
a match list that large is a pipeline product that belongs
in the pipeline, with its summary imported as a manual
solution.  The cap is a statement about where this tool's
responsibility ends.

Refits and identity
-------------------
Refitting the same matches under a new code produces the
same coefficients, because the arithmetic is exact and the
inputs are identical.  The two solutions are nevertheless
distinct records with distinct audit histories, and the
system does not merge them: identity in this domain is
provenance, not content.  An operator who refits after
dropping a suspect line gets a new code, a new residual
report, and a drift comparison against the incumbent that
shows what the dropped line was doing to the calibration.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from fractions import Fraction

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_spectroscopy as vs
from astrovault import wave_fit
from astrovault.errors import conflict, refuse, state
from astrovault.registry_list import paged_table
from astrovault.registry_write import ensure_absent, fetch_by_id, insert_row
from astrovault.store import Row, Store
from astrovault.wavelength_solutions import (
    enrich_solution,
    solution_values,
    validate_polynomial,
    validate_setup,
    validate_solution_identity,
)

MatchInput = str | tuple[int, int] | Mapping[str, object]


def _parse_match_spec(spec: str) -> dict[str, object]:
    """One CLI match spec: ``PIXEL_MILLI:WAVELENGTH_MILLI`` or ``PIXEL_MILLI@LINE_ID``."""
    text = vt.require_text(spec, "match", max_length=64)
    try:
        if "@" in text:
            pixel_text, line_text = text.split("@", 1)
            return {"pixel_milli": int(pixel_text), "lamp_line_id": int(line_text)}
        pixel_text, wavelength_text = text.split(":", 1)
        return {
            "pixel_milli": int(pixel_text),
            "wavelength_milli_angstrom": int(wavelength_text),
        }
    except ValueError:
        raise refuse(
            "invalid_match",
            f"match must be PIXEL_MILLI:WAVELENGTH_MILLI or PIXEL_MILLI@LINE_ID: {text!r}",
        ) from None


def _resolve_matches(
    store: Store, matches: Sequence[MatchInput], lamp_code: str | None
) -> list[dict[str, object]]:
    """Normalise match inputs, resolving catalogue line citations."""
    lamp_type = None
    if lamp_code is not None:
        lamp_type = str(store.fetch("arc_lamps", lamp_code, "lamp")["lamp_type"])
    resolved: list[dict[str, object]] = []
    seen: set[tuple[int, int]] = set()
    for match in matches:
        if isinstance(match, str):
            entry = _parse_match_spec(match)
        elif isinstance(match, tuple):
            entry = {"pixel_milli": match[0], "wavelength_milli_angstrom": match[1]}
        else:
            entry = dict(match)
        pixel_milli = vn.require_int(
            entry.get("pixel_milli"),  # type: ignore[arg-type]
            "pixel_milli",
            minimum=vs.MIN_PIXEL_MILLI,
            maximum=vs.MAX_PIXEL_MILLI,
        )
        line_id = vn.optional_id(entry.get("lamp_line_id"), "lamp_line_id")  # type: ignore[arg-type]
        species = vt.optional_text(str(entry.get("species", "")), "species", max_length=100)
        if line_id is not None:
            line = fetch_by_id(store, "lamp_lines", line_id, "lamp_line")
            if lamp_type is not None and line["lamp_type"] != lamp_type:
                raise state(
                    "lamp_line_type_mismatch",
                    f"lamp line {line_id} is a {line['lamp_type']} line; "
                    f"lamp {lamp_code} is {lamp_type}",
                )
            wavelength = int(line["wavelength_milli_angstrom"])
            species = str(line["species"])
        else:
            wavelength = vn.require_int(
                entry.get("wavelength_milli_angstrom"),  # type: ignore[arg-type]
                "wavelength_milli_angstrom",
                minimum=vs.MIN_WAVELENGTH_MILLI_ANGSTROM,
                maximum=vs.MAX_WAVELENGTH_MILLI_ANGSTROM,
            )
        if (pixel_milli, wavelength) in seen:
            raise conflict(
                "duplicate_match",
                f"duplicate fit match at pixel_milli {pixel_milli}, "
                f"wavelength_milli_angstrom {wavelength}",
            )
        seen.add((pixel_milli, wavelength))
        resolved.append(
            {
                "pixel_milli": pixel_milli,
                "wavelength_milli_angstrom": wavelength,
                "lamp_line_id": line_id,
                "species": species,
            }
        )
    return resolved


def fit_solution(
    store: Store,
    *,
    actor: str,
    code: str,
    instrument_code: str,
    matches: Sequence[MatchInput],
    config_code: str | None = None,
    lamp_code: str | None = None,
    degree: int = 2,
    notes: str = "",
) -> Row:
    """Fit a draft solution from pixel/wavelength matches, audited.

    Exact rational least squares (``wave_fit``); the stored RMS
    and residuals describe the rounded nano-unit coefficients
    actually kept. Match rows are stored beside the solution.
    """
    actor, code, instrument_code, config_code, lamp_code, degree = validate_solution_identity(
        actor, code, instrument_code, config_code, lamp_code, degree
    )
    with store.transaction():
        validate_setup(store, instrument_code, config_code, lamp_code)
        resolved = _resolve_matches(store, matches, lamp_code)
        result = wave_fit.fit_polynomial(
            [
                (int(str(entry["pixel_milli"])), int(str(entry["wavelength_milli_angstrom"])))
                for entry in resolved
            ],
            degree,
        )
        coefficients = result["coefficients"]
        assert isinstance(coefficients, tuple)  # noqa: S101 - fit contract
        pixel_min = int(str(result["pixel_min_milli"]))
        pixel_max = int(str(result["pixel_max_milli"]))
        validate_polynomial(degree, coefficients, pixel_min, pixel_max)
        identity = (actor, code, instrument_code, config_code, lamp_code, degree)
        values = solution_values(
            identity,
            coefficients=coefficients,
            pixel_min_milli=pixel_min,
            pixel_max_milli=pixel_max,
            rms_milli_angstrom=int(str(result["rms_milli_angstrom"])),
            max_residual_milli_angstrom=int(str(result["max_residual_milli_angstrom"])),
            line_count=len(resolved),
            notes=notes,
        )
        ensure_absent(store, "wavelength_solutions", code, "wavesol")
        insert_row(store, "wavelength_solutions", values)
        residuals = result["residuals"]
        assert isinstance(residuals, list)  # noqa: S101 - fit contract
        for entry, residual in zip(resolved, residuals, strict=True):
            assert isinstance(residual, Fraction)  # noqa: S101 - fit contract
            insert_row(
                store,
                "wave_solution_matches",
                {
                    "solution_code": code,
                    **entry,
                    "residual_milli_angstrom": vn.round_half_even_fraction(residual),
                },
            )
        store.audit_action(
            actor,
            "wavesol.fit",
            code,
            instrument=instrument_code,
            config=config_code,
            lamp=lamp_code,
            degree=degree,
            line_count=len(resolved),
            rms_milli_angstrom=values["rms_milli_angstrom"],
        )
        row = enrich_solution(store.fetch("wavelength_solutions", code, "wavesol"))
        row["exact_fit"] = bool(result["exact_fit"])
        return row


def list_solution_matches(
    store: Store, code: str, limit: int = 100, offset: int = 0
) -> tuple[list[Row], int]:
    """Paged fit matches for one solution, in pixel order."""
    code = vt.require_code(code)
    store.fetch("wavelength_solutions", code, "wavesol")
    rows, total = paged_table(
        store,
        "wave_solution_matches",
        equals={"solution_code": code},
        order_by="pixel_milli, id",
        page=(limit, offset),
    )
    for row in rows:
        row["wavelength_angstrom"] = vn.format_milli(int(row["wavelength_milli_angstrom"]))
        row["pixel"] = vn.format_milli(int(row["pixel_milli"]))
    return rows, total
