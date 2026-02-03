"""Exact wavelength-polynomial arithmetic: fit, evaluate, invert.

A wavelength solution is a polynomial in pixel position whose
coefficients are integer nano-units of a milli-angstrom (see
``vocab_spectroscopy``). Fitting is unweighted least squares by
exact rational normal equations: pixel positions are milli-pixel
integers and wavelengths milli-angstrom integers, so every
normal-equation entry is an exact Fraction and the solution of
the (at most 4x4) system is exact until the single stated
rounding of each coefficient to nano-units. Residuals, RMS, and
the maximum residual are then computed from the *stored*
(rounded) coefficients, so the reported fit quality is the
quality of the solution actually kept, not of an idealised
pre-rounding fit.

Unweighted is deliberate: arc-line centroid uncertainties are
rarely recorded honestly, and inventing weights from catalogue
intensity would be false sophistication. No outlier rejection is
performed — a misidentified line pulls the fit, and the RMS and
per-match residuals are how the operator sees it, exactly as
with ephemeris refinement. A fit whose polynomial is not
monotonic over its pixel range is refused: a spectrograph
solution that folds back on itself cannot be inverted, and
storing it would poison every later apply/inverse.

Inversion is bisection on the monotonic interval with exact
Fraction evaluations — no float anywhere — stopping once the
bracket is narrower than half a milli-pixel, so the rounded
milli-pixel answer is the true inverse to the stored precision.

Why exact arithmetic
--------------------
A wavelength solution is applied to every pixel of every
spectrum taken under it, so a rounding choice made at fit
time is amplified across the whole archive.  Floating-point
least squares would make that choice depend on summation
order, library version, and the machine that happened to run
the fit.  Rational normal equations remove the question: the
same matches and degree produce the same coefficients on any
host, forever, and a reviewer can recompute them by hand.

The price is deliberate.  Normal equations square the
condition number, which is why the degree stops at three and
the match count is capped; beyond that, exactness would be
preserving noise with great precision.  Within those bounds
the fractions stay small enough to be fast and large enough
to be honest.

Residuals describe the stored coefficients, not the ideal
rational fit.  Rounding to nano-units moves each predicted
wavelength by at most half a nano-angstrom, far below any
centroid error, but the report still measures what was kept.
An RMS computed from unrounded values would be a claim about
a solution nobody can apply.

Monotonicity is checked on the derivative, not sampled.  A
cubic can agree with itself at every sampled pixel and still
fold between two of them; the derivative's vertex is where
the fold hides, so that is where the check looks.  A solution
that touches zero slope inside its range is refused even if
it never quite reverses, because inversion there is a coin
flip dressed as arithmetic.

A hand-checkable fit
--------------------
Four matches at pixels 0, 1, 2, 3 with wavelengths offset by
0, 2000, 3000, and 6000 milli-angstrom from a round base
fit a line of slope 1900 and intercept minus 100, by the
ordinary least-squares formulae anyone can verify on paper.
The residuals are 100, 200, minus 700, and 400; their
squares sum to 700000, the mean is 175000, and the root is
418.33, reported as 418.  The test suite pins every one of
those numbers, so a refactor that changed the arithmetic
would fail loudly rather than drift quietly.

Inversion bisects on exact fractions.  Each halving of the
pixel interval is rational, the comparison against the
target wavelength is exact, and the loop ends when the
interval is narrower than a milli-pixel, at which point
half-even rounding gives the reported position.  Newton
iteration would converge faster and occasionally jump
outside the interval on a cubic with a flat shoulder;
bisection cannot leave the bracket, and fifty iterations
of cheap fraction arithmetic cost nothing beside a database
round trip.

Coefficient bounds exist to catch unit errors at the door.
A constant term claiming a wavelength of a million angstrom,
or a slope of ten thousand angstrom per pixel, is not a
spectrograph anyone operates; it is a milli-angstrom value
pasted into a nano-unit field.  Refusing it with a named
error beats storing a solution whose every application is
nonsense that still parses.

The singular case is worth stating plainly: matches at
fewer distinct pixels than the degree plus one cannot
constrain the polynomial, however many rows repeat those
pixels.  The fit refuses on distinct-pixel count before
building the normal equations, so the error names the real
problem instead of surfacing as a zero pivot mid-elimination.

Numerical behaviour at the bounds
---------------------------------
Pixel positions enter the normal equations as fractions of
milli-pixels, so a detector four thousand pixels wide
produces entries around ten to the twenty-first power in
the cubic corner.  Python integers absorb that without
comment, and the fraction reduction keeps numerators
manageable; the five-hundred-match cap bounds the sum.
This is the practical reason exact arithmetic is viable
here while it would not be for a two-dimensional detector
model with cross terms -- the problem size is honestly
small, and the implementation spends that headroom on
exactness rather than on speed nobody needs.

Rounding ties go to even, matching the rest of the
system.  A coefficient landing exactly on a half nano-unit
is measure-zero in practice, but deterministic behaviour
at ties is what makes two runs on two machines agree
bit for bit, which is the property the exact fit exists
to provide.

Relationship to the domain layer
-------------------------------
This module knows polynomials, pixels, and milli-angstrom,
and nothing about instruments, lamps, or databases.  The
domain layer decides whether a fit may be stored, what it
calibrates, and who fitted it; the arithmetic layer decides
what the coefficients are.  Keeping the boundary there
means the hand-computed oracles test pure functions with
no fixture, and a future two-dimensional model would be a
new arithmetic module beside this one rather than surgery
inside it.
"""

from __future__ import annotations

import math
from fractions import Fraction

from astrovault import validation_numbers as vn
from astrovault import vocab_spectroscopy as vs
from astrovault.errors import refuse, state

# One fit match: (pixel_milli, wavelength_milli_angstrom).
Match = tuple[int, int]
Coefficients = tuple[int, int, int, int]


def evaluate(coefficients: Coefficients, pixel_milli: int) -> Fraction:
    """Exact wavelength in milli-angstrom at a milli-pixel position."""
    pixel = Fraction(pixel_milli, 1000)
    total = Fraction(0)
    power = Fraction(1)
    for coefficient in coefficients:
        total += Fraction(coefficient, vs.COEFF_NANO_SCALE) * power
        power *= pixel
    return total


def derivative(coefficients: Coefficients, pixel_milli: int) -> Fraction:
    """Exact d(wavelength)/d(pixel) in milli-angstrom per pixel."""
    pixel = Fraction(pixel_milli, 1000)
    total = Fraction(0)
    power = Fraction(1)
    for degree in (1, 2, 3):
        total += Fraction(degree * coefficients[degree], vs.COEFF_NANO_SCALE) * power
        power *= pixel
    return total


def monotonic_direction(
    coefficients: Coefficients, pixel_min_milli: int, pixel_max_milli: int
) -> int:
    """+1 increasing, -1 decreasing, 0 not monotonic over the range.

    The derivative is at most quadratic, so its sign on an
    interval is settled by the endpoints and, for a cubic
    solution, the derivative's vertex when it falls inside.
    A derivative that touches zero inside the range is not
    monotonic for inversion purposes and reports 0.
    """
    points = [pixel_min_milli, pixel_max_milli]
    quadratic = coefficients[2]
    cubic = coefficients[3]
    if cubic != 0:
        # Vertex of derivative c1 + 2 c2 x + 3 c3 x^2 at x=-c2/(3 c3)
        # pixels; in milli-pixels that is -1000*c2/(3*c3).
        vertex = Fraction(-1000 * quadratic, 3 * cubic)
        if pixel_min_milli < vertex < pixel_max_milli:
            points.append(vn.round_half_even_fraction(vertex))
    signs = set()
    for point in points:
        slope = derivative(coefficients, point)
        signs.add(1 if slope > 0 else -1 if slope < 0 else 0)
    if signs == {1}:
        return 1
    if signs == {-1}:
        return -1
    return 0


def _solve(matrix: list[list[Fraction]], vector: list[Fraction]) -> list[Fraction]:
    """Exact Gaussian elimination with partial pivoting by magnitude."""
    size = len(vector)
    rows = [row[:] + [vector[index]] for index, row in enumerate(matrix)]
    for column in range(size):
        pivot = max(range(column, size), key=lambda r: abs(rows[r][column]))
        if rows[pivot][column] == 0:
            raise state(
                "fit_singular",
                "the line matches do not determine a polynomial of this degree",
            )
        rows[column], rows[pivot] = rows[pivot], rows[column]
        divisor = rows[column][column]
        rows[column] = [value / divisor for value in rows[column]]
        for other in range(size):
            if other != column and rows[other][column] != 0:
                factor = rows[other][column]
                rows[other] = [
                    value - factor * pivot_value
                    for value, pivot_value in zip(rows[other], rows[column], strict=True)
                ]
    return [rows[index][size] for index in range(size)]


def _rms_milli(residuals: list[Fraction]) -> int:
    """Root-mean-square residual in milli-angstrom, rounded half-even.

    Computed on the exact mean square: the integer whose square
    is nearest, ties to even, without ever taking a float root.
    """
    mean_square = sum((r * r for r in residuals), Fraction(0)) / len(residuals)
    root = math.isqrt(mean_square.numerator // mean_square.denominator)
    # Compare mean_square with (root + 1/2)^2 exactly.
    midpoint_square = Fraction((2 * root + 1) ** 2, 4)
    if mean_square > midpoint_square or (mean_square == midpoint_square and root % 2 == 1):
        root += 1
    return root


def fit_polynomial(matches: list[Match], degree: int) -> dict[str, object]:
    """Least-squares polynomial through pixel/wavelength matches.

    Returns nano-unit coefficients (padded to four), per-match
    residuals as exact Fractions in milli-angstrom (observed
    minus fitted, from the rounded coefficients), RMS and
    maximum absolute residual in whole milli-angstrom, and the
    pixel span the matches cover. Refuses too few distinct
    pixels, a singular system, and a non-monotonic result.
    """
    degree = vn.require_int(degree, "degree", minimum=vs.MIN_DEGREE, maximum=vs.MAX_DEGREE)
    if len(matches) > vs.MAX_FIT_MATCHES:
        raise refuse(
            "too_many_matches",
            f"a fit takes at most {vs.MAX_FIT_MATCHES} matches: {len(matches)}",
        )
    distinct = {pixel for pixel, _wavelength in matches}
    if len(matches) < degree + 1 or len(distinct) < degree + 1:
        raise state(
            "insufficient_matches",
            f"a degree-{degree} fit needs at least {degree + 1} matches "
            f"at distinct pixels: {len(matches)} given",
        )
    size = degree + 1
    matrix = [[Fraction(0)] * size for _ in range(size)]
    vector = [Fraction(0)] * size
    for pixel_milli, wavelength in matches:
        pixel = Fraction(pixel_milli, 1000)
        powers = [Fraction(1)]
        for _ in range(2 * degree):
            powers.append(powers[-1] * pixel)
        for row in range(size):
            vector[row] += powers[row] * wavelength
            for column in range(size):
                matrix[row][column] += powers[row + column]
    exact = _solve(matrix, vector)
    rounded = [
        vn.round_half_even_fraction(coefficient * vs.COEFF_NANO_SCALE) for coefficient in exact
    ]
    coefficients: Coefficients = (
        rounded[0],
        rounded[1] if size > 1 else 0,
        rounded[2] if size > 2 else 0,
        rounded[3] if size > 3 else 0,
    )
    for coefficient in coefficients:
        if abs(coefficient) > vs.MAX_COEFF_NANO:
            raise state(
                "fit_out_of_bounds",
                "the fitted coefficients exceed the declared nano-unit bounds",
            )
    pixel_min = min(distinct)
    pixel_max = max(distinct)
    if monotonic_direction(coefficients, pixel_min, pixel_max) == 0:
        raise state(
            "fit_not_monotonic",
            "the fitted polynomial is not monotonic over the matched pixel range",
        )
    residuals = [
        Fraction(wavelength) - evaluate(coefficients, pixel_milli)
        for pixel_milli, wavelength in matches
    ]
    return {
        "coefficients": coefficients,
        "residuals": residuals,
        "rms_milli_angstrom": _rms_milli(residuals),
        "max_residual_milli_angstrom": max(
            vn.round_half_even_fraction(abs(residual)) for residual in residuals
        ),
        "pixel_min_milli": pixel_min,
        "pixel_max_milli": pixel_max,
        "exact_fit": len(matches) == size,
    }


def invert(
    coefficients: Coefficients,
    pixel_min_milli: int,
    pixel_max_milli: int,
    wavelength_milli_angstrom: int,
) -> int:
    """Milli-pixel whose wavelength is the given milli-angstrom.

    Bisection on the monotonic interval with exact evaluations.
    A wavelength outside the solution's endpoint range is a
    state refusal, never an extrapolation.
    """
    direction = monotonic_direction(coefficients, pixel_min_milli, pixel_max_milli)
    if direction == 0:
        raise state(
            "solution_not_monotonic",
            "the wavelength solution is not monotonic over its pixel range",
        )
    low = Fraction(pixel_min_milli)
    high = Fraction(pixel_max_milli)
    target = Fraction(wavelength_milli_angstrom)
    low_wave = evaluate(coefficients, pixel_min_milli)
    high_wave = evaluate(coefficients, pixel_max_milli)
    if not min(low_wave, high_wave) <= target <= max(low_wave, high_wave):
        raise state(
            "wavelength_out_of_range",
            f"wavelength {vn.format_milli(wavelength_milli_angstrom)} angstrom is outside "
            f"the solution range {vn.format_milli(vn.round_half_even_fraction(low_wave))} "
            f"to {vn.format_milli(vn.round_half_even_fraction(high_wave))} angstrom",
        )
    while high - low > Fraction(1, 2):
        middle = (low + high) / 2
        pixel = middle / 1000
        wave = sum(
            Fraction(coefficient, vs.COEFF_NANO_SCALE) * pixel**power
            for power, coefficient in enumerate(coefficients)
        )
        if (wave - target) * direction < 0:
            low = middle
        elif wave == target:
            return vn.round_half_even_fraction(middle)
        else:
            high = middle
    return vn.round_half_even_fraction((low + high) / 2)
