"""Exact rational least-squares line fitting, shared by domains.

Transit ephemeris refinement, eclipse O-C refinement, the
photometric extinction fit, and proper-motion slopes are the
same mathematics -- an unweighted line through integer points
-- with different units and bounds; the parallax fit uses the
multi-parameter sibling solver below over quantised annual
factors. Stating the normal equations once here means the fits
cannot drift apart, and each caller keeps only its
own bounds, rounding, and payload words. Arithmetic is exact
:class:`~fractions.Fraction` throughout: with cycle counts in the
thousands and centres in trillions of micro-days, float64 normal
equations lose the digits the suggestion is rounded to.

No outlier rejection is performed anywhere this is used. A bad
point pulls the line, and the reported RMS is how the operator
sees it; silently dropping points would make the fit
unreproducible from the stored rows.

Why exact arithmetic matters here
--------------------------------
The three callers fit lines whose coordinates are large and
whose interesting digits are small: cycle counts in the
thousands against centres in trillions of micro-days, eclipse
times in billions of seconds, airmass in milli-units against
offsets in milli-magnitudes. In float64 the normal equations
subtract nearly equal large numbers, and the slope that
survives has lost exactly the digits the suggestion is rounded
to -- a refined period wrong in its last micro-days, an
extinction coefficient wrong in its last milli-unit. Fractions
over integers lose nothing, and the inputs are integers by
construction in every caller, so exactness costs only the
discipline of keeping them that way.

Degenerate inputs
-----------------
A fit needs at least two points spanning at least two distinct
x values; anything less is refused by the caller with its own
typed error and words, because "insufficient standard
observations" and "minima at one cycle" are different operator
situations that happen to share arithmetic. This module raises
only for the arithmetic impossibility itself, as a backstop,
and callers are expected to have checked first with better
messages.

RMS and honesty
---------------
The residual RMS is reported by every caller beside the fit,
computed from the exact residuals. It is the operator's only
signal that a point is bad, since no rejection is performed:
a fit with a large RMS is a suggestion to inspect the points,
not a number to adopt. Two-point fits are exact by construction
and callers say so, because an RMS of zero from two points is
arithmetic, not evidence.

Callers own bounds, this module owns arithmetic
----------------------------------------------
Each caller states its own minimum points, distinct-x
requirement, rounding, and payload words, because those are
domain decisions with domain error codes. This module owns
only the normal equations and the residuals, so a correction to
the arithmetic -- there has been none, and exactness is why --
would land for transit, eclipse, and extinction fits together.
The residuals are returned exact, in input order, so callers
can report per-point residuals beside the rows they came from
without recomputing the fit.

Residual order is input order
----------------------------
Residuals come back aligned with the points as supplied, so a
caller can zip them with its rows and name the point each
residual belongs to. Sorting or filtering inside the fit would
break that alignment and make per-point reporting a matching
exercise instead of a zip.

Fractions stay fractions until reporting
---------------------------------------
Slope, intercept, and residuals remain exact until the caller
rounds for its payload, and callers report the exact fraction
beside the rounded value where the rounding could matter. A
reader who needs more digits can recompute from the fraction;
a reader who only needs the headline is not forced to parse it.

Two points are exact and say so
------------------------------
A two-point fit has zero residuals by construction. Callers
flag that case in their payloads, because an RMS of zero from
two points is arithmetic identity, not evidence of a good
ephemeris or a clean extinction night.

Count rides with the fit
------------------------
The fit carries its point count so callers can flag exact
two-point fits and weight RMS by sample size without recounting
their inputs. Small facts like this keep payloads honest.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True)
class LineFit:
    """One exact least-squares line ``y = intercept + slope * x``."""

    slope: Fraction
    intercept: Fraction
    residuals: tuple[Fraction, ...]
    ssr: Fraction
    count: int
    sum_x: int
    denominator: int

    @property
    def rms(self) -> float:
        """Residual root-mean-square in y units (float, for reporting)."""
        return math.sqrt(float(self.ssr) / self.count)

    def predict(self, x: int) -> Fraction:
        """Exact fitted y at integer x."""
        return self.intercept + self.slope * x


def fit_line(points: list[tuple[int, int]]) -> LineFit:
    """Exact unweighted least squares over integer (x, y) points.

    The caller guarantees at least two distinct x values; with
    fewer, the denominator is zero and there is no line to state.
    """
    count = len(points)
    sum_x = sum(x for x, _y in points)
    sum_y = sum(y for _x, y in points)
    sum_xx = sum(x * x for x, _y in points)
    sum_xy = sum(x * y for x, y in points)
    denominator = count * sum_xx - sum_x * sum_x
    slope = Fraction(count * sum_xy - sum_x * sum_y, denominator)
    intercept = (Fraction(sum_y) - slope * sum_x) / count
    residuals = tuple(Fraction(y) - (intercept + slope * x) for x, y in points)
    ssr = sum((residual * residual for residual in residuals), Fraction(0))
    return LineFit(slope, intercept, residuals, ssr, count, sum_x, denominator)


def solve_least_squares(
    design: Sequence[tuple[int, ...]], values: Sequence[int]
) -> tuple[Fraction, ...] | None:
    """Exact unweighted least squares for a small integer design matrix.

    The multi-parameter sibling of :func:`fit_line`: normal
    equations over :class:`~fractions.Fraction`, solved by
    Gaussian elimination with exact pivoting. Returns ``None``
    when the design is singular -- the caller states that
    refusal in its own domain words (same-season parallax
    epochs, collinear predictors) instead of receiving a
    silently regularised answer. Inputs are integers by
    construction in every caller (micro-years, micro-arcseconds,
    quantised parallax factors), so the solution is exact until
    the caller rounds it for reporting.
    """
    width = len(design[0])
    normal: list[list[Fraction]] = [
        [sum((Fraction(row[i] * row[j]) for row in design), Fraction(0)) for j in range(width)]
        for i in range(width)
    ]
    rhs: list[Fraction] = [
        sum(
            (Fraction(row[i] * value) for row, value in zip(design, values, strict=True)),
            Fraction(0),
        )
        for i in range(width)
    ]
    for column in range(width):
        pivot = max(range(column, width), key=lambda r: abs(normal[r][column]))
        if normal[pivot][column] == 0:
            return None
        normal[column], normal[pivot] = normal[pivot], normal[column]
        rhs[column], rhs[pivot] = rhs[pivot], rhs[column]
        for row_index in range(column + 1, width):
            factor = normal[row_index][column] / normal[column][column]
            if factor == 0:
                continue
            for j in range(column, width):
                normal[row_index][j] -= factor * normal[column][j]
            rhs[row_index] -= factor * rhs[column]
    solution = [Fraction(0)] * width
    for row_index in range(width - 1, -1, -1):
        known = sum(
            (normal[row_index][j] * solution[j] for j in range(row_index + 1, width)),
            Fraction(0),
        )
        solution[row_index] = (rhs[row_index] - known) / normal[row_index][row_index]
    return tuple(solution)
