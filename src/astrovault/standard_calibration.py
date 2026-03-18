"""Zero-points and extinction fits from standard-star observations.

Both reports read the same evidence -- ``good`` points of active
standard stars in one filter on one instrument on one night,
beside their catalogue magnitudes -- and answer different
questions. The zero-point is the exact median offset
(measured - catalogue): the night's calibration constant with no
airmass model, robust to one bad standard. The extinction fit
regresses offset against airmass with exact Fraction least
squares (the shared ``exact_fit`` line): the slope is the
extinction coefficient in milli-magnitudes per unit airmass,
the intercept the zero-point extrapolated to zero airmass, and
the residuals show which standard disagreed.

Neither report invents evidence. No standard observed that
night is a partial answer (``ok`` false) for the zero-point and
a typed refusal for the fit, which additionally needs at least
three points spanning at least two airmasses -- a slope through
one airmass is not a measurement. Points without a recorded
airmass join the zero-point but not the fit, and the payload
counts them so the exclusion is visible.

Zero-point and extinction are one fit, reported two ways
-------------------------------------------------------
The zero-point report is the median offset of active standards
that night: robust, exact, and honest about its sample. The
extinction fit is the regression of offset against airmass:
its intercept is a zero-point at zero airmass and its slope is
the extinction coefficient, and the two reports will differ
whenever the night's standards span airmass unevenly. Reporting
both, with their samples and residuals, lets the operator see
whether tonight's calibration is a constant or a slope --
collapsing them into one number would hide exactly the
atmospheric behaviour the standards were observed to measure.

Why active standards only
------------------------
Candidate standards are recorded but anchor nothing, and
retired standards anchor nothing again. The activation decision
is the operator's trust judgement, made once in the catalogue,
and the fits honour it mechanically. A fit that quietly
included candidates "because they looked consistent" would
make the catalogue status meaningless and past calibrations
unreproducible, since nobody could tell which standards a
given night's zero-point actually rested on. The payload lists
the standards used, so the answer is checkable either way.

Insufficient data is partial, not zero
--------------------------------------
A night with no active standard measured has no zero-point,
and the report says so with ``ok`` false and exit 1 rather than
reporting an offset of zero. Zero is a measurement; absence is
not. The same rule governs the extinction fit's floor of three
points spanning two airmasses: below it, the honest answer is
the refusal with the count shown.

Reports name their sample
-------------------------
Every calibration report lists the standard observations it
rested on -- standard, point, instant, offset, airmass -- so a
zero-point can be re-derived by hand from the payload alone.
A calibration that cannot be checked from its own report is a
number an operator must take on faith, and faith is not a
calibration strategy. The sample list is also how a bad
standard is spotted: one offset far from its peers, named.

Airmass honesty
--------------
Points without recorded airmass are excluded from the
extinction fit and counted in the report as excluded. Deriving
airmass from coordinates would mix two provenances in one fit
and make the slope depend on a refraction model the payload
does not name. The excluded count is the operator's signal to
fix the pipeline that dropped the airmass, which is where the
fix belongs.

Median zero-point, regression extinction
---------------------------------------
The zero-point uses the median because it must survive one bad
standard; the extinction fit uses least squares because it must
use the airmass spread. Different estimators for different
questions, each stated in its method field, is not
inconsistency -- it is the statistics matching the question.

Partial is an answer, not an error
---------------------------------
A night that cannot be calibrated returns a complete report
with ``ok`` false and exit 1. The operator learns what was
missing; the pipeline stops; nobody calibrates against an
invented zero. That is the contract every calibration surface
here keeps.
"""






from __future__ import annotations

import math

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault.errors import state
from astrovault.exact_fit import fit_line
from astrovault.photometry_common import median_fraction, median_milli, night_window, require_filter
from astrovault.store import Row, Store


def _standard_observations(
    store: Store, filter_name: str, instrument_code: str, night: str
) -> list[Row]:
    """Good points of active standards with catalogue magnitudes, one night."""
    start, end = night_window(night)
    return store.query(
        "SELECT p.id AS point_id, p.observed_at, p.magnitude_milli, p.airmass_milli, "
        "s.code AS standard_code, s.target_code, m.magnitude_milli AS catalogue_milli "
        "FROM photometry_points p "
        "JOIN standard_stars s ON s.target_code = p.target_code AND s.status = 'active' "
        "JOIN standard_star_magnitudes m "
        "ON m.standard_code = s.code AND m.filter_name = p.filter_name "
        "WHERE p.filter_name = ? AND p.instrument_code = ? AND p.quality = 'good' "
        "AND p.observed_at >= ? AND p.observed_at < ? "
        "ORDER BY p.observed_at, p.id",
        (filter_name, instrument_code, start, end),
    )


def _checked_scope(store: Store, filter_name: str, instrument_code: str) -> tuple[str, str]:
    instrument_code = vt.require_code(instrument_code, "instrument_code")
    store.fetch("instruments", instrument_code, "instrument")
    return require_filter(filter_name), instrument_code


def zero_point(
    store: Store, *, filter_name: str, instrument_code: str, night: str
) -> dict[str, object]:
    """Exact median standard-star offset for one night/instrument/filter."""
    filter_name, instrument_code = _checked_scope(store, filter_name, instrument_code)
    rows = _standard_observations(store, filter_name, instrument_code, night)
    offsets = [int(row["magnitude_milli"]) - int(row["catalogue_milli"]) for row in rows]
    exact = median_fraction(offsets) if offsets else None
    records: list[Row] = [
        {
            "standard_code": row["standard_code"],
            "target_code": row["target_code"],
            "point_id": row["point_id"],
            "observed_at": row["observed_at"],
            "measured_milli": row["magnitude_milli"],
            "catalogue_milli": row["catalogue_milli"],
            "offset_milli": int(row["magnitude_milli"]) - int(row["catalogue_milli"]),
            "airmass_milli": row["airmass_milli"],
        }
        for row in rows
    ]
    return {
        "ok": bool(offsets),
        "filter_name": filter_name,
        "instrument_code": instrument_code,
        "night": night,
        "method": "median standard-star offset (measured minus catalogue)",
        "zero_point_milli": median_milli(offsets) if offsets else None,
        "zero_point_exact_milli": (
            f"{exact.numerator}/{exact.denominator}" if exact is not None else None
        ),
        "standard_count": len({str(row["standard_code"]) for row in rows}),
        "records": records,
        "total": len(records),
    }


def extinction_fit(
    store: Store, *, filter_name: str, instrument_code: str, night: str
) -> dict[str, object]:
    """Exact linear extinction fit: offset against airmass, one night.

    Slope and intercept are exact Fractions from the shared line
    fit over (airmass_milli, offset_milli); the reported
    coefficient rescales the slope to milli-magnitudes per unit
    airmass and rounds half-even, with the exact fraction beside
    it. Residual RMS is reported in milli-magnitudes.
    """
    filter_name, instrument_code = _checked_scope(store, filter_name, instrument_code)
    rows = _standard_observations(store, filter_name, instrument_code, night)
    fitted = [row for row in rows if row["airmass_milli"] is not None]
    points = [
        (int(row["airmass_milli"]), int(row["magnitude_milli"]) - int(row["catalogue_milli"]))
        for row in fitted
    ]
    if len(points) < 3 or len({airmass for airmass, _offset in points}) < 2:
        raise state(
            "insufficient_standard_observations",
            f"extinction fit needs at least 3 standard points spanning 2 airmasses; "
            f"{night} {filter_name} on {instrument_code} has {len(points)} "
            f"with airmass ({len(rows)} standard points in all)",
        )
    fit = fit_line(points)
    coefficient = fit.slope * 1000  # milli-mag per unit airmass
    records: list[Row] = []
    for row, residual in zip(fitted, fit.residuals, strict=True):
        records.append(
            {
                "standard_code": row["standard_code"],
                "point_id": row["point_id"],
                "observed_at": row["observed_at"],
                "airmass_milli": row["airmass_milli"],
                "offset_milli": int(row["magnitude_milli"]) - int(row["catalogue_milli"]),
                "residual_milli": vn.round_half_even_fraction(residual),
            }
        )
    return {
        "filter_name": filter_name,
        "instrument_code": instrument_code,
        "night": night,
        "method": "exact Fraction least squares, offset vs airmass",
        "observation_count": len(points),
        "without_airmass_count": len(rows) - len(fitted),
        "extinction_milli_per_airmass": vn.round_half_even_fraction(coefficient),
        "extinction_exact": f"{coefficient.numerator}/{coefficient.denominator}",
        "zero_point_milli": vn.round_half_even_fraction(fit.intercept),
        "zero_point_exact_milli": f"{fit.intercept.numerator}/{fit.intercept.denominator}",
        "rms_milli": round(math.sqrt(float(fit.ssr) / len(points))),
        "records": records,
        "total": len(records),
    }
