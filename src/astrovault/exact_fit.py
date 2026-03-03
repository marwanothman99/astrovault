"""Exact rational least-squares line fitting, shared by domains.

Transit ephemeris refinement, eclipse O-C refinement, and the
photometric extinction fit are the same mathematics -- an
unweighted line through integer points -- with different units
and bounds. Stating the normal equations once here means the
three fits cannot drift apart, and each caller keeps only its
own bounds, rounding, and payload words. Arithmetic is exact
:class:`~fractions.Fraction` throughout: with cycle counts in the
thousands and centres in trillions of micro-days, float64 normal
equations lose the digits the suggestion is rounded to.

No outlier rejection is performed anywhere this is used. A bad
point pulls the line, and the reported RMS is how the operator
sees it; silently dropping points would make the fit
unreproducible from the stored rows.
"""

from __future__ import annotations

import math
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
