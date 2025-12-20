"""Declared vocabularies: spectroscopy calibration and spectral features.

Wavelengths are exact integer milli-angstrom everywhere (6562.8
angstrom is 6_562_800), so a line identification, a residual, and
a Doppler shift never accumulate binary-float error. Pixel
positions are integer milli-pixels, because an arc-line centroid
is routinely measured to a fraction of a pixel and rounding it to
a whole pixel would throw away the measurement the fit exists to
use. Polynomial coefficients are integer nano-units of a
milli-angstrom: the wavelength in milli-angstrom at pixel ``x``
(real, not milli-pixels) is ``sum(coeff_nano[i] * x**i) / 1e9``.
A constant term for 5000 angstrom is therefore 5_000_000_000_000_000
nano-units, comfortably inside a signed 64-bit integer, and a
quadratic term of 1e-5 milli-angstrom per pixel squared is 10000
nano-units — nine decimal digits of coefficient, far finer than
any arc fit can claim, so storing the rounded coefficient loses
nothing the residuals could show.

The lamp-type spellings keep their chemical capitalisation
(``ThAr``, ``HgCd``) because that is how lamp atlases and
instrument manuals write them; a lower-cased ``thar`` is refused
rather than silently normalised, so scripts state the type the
way the hardware is labelled. Lamp status separates ``installed``
(in the spectrograph, taking usage) from ``spare`` (on the shelf),
``failed`` (struck but unusable, awaiting repair or disposal),
and ``retired`` (terminal). A failed lamp may return to ``spare``
after repair; a retired lamp never returns, because its lifetime
accounting is closed.

Wavelength solutions are ``draft`` until activated, ``active``
for exactly one solution per instrument and configuration, and
``superseded`` once a successor takes over (or a draft is
discarded). A superseded solution may be re-activated to roll
back, mirroring instrument configurations. Coefficients never
change after creation: a better fit is a new solution, so a
spectrum reduced under an old solution stays reproducible.

Bounds are declared once here. Wavelengths run from 100 angstrom
(far ultraviolet) to 100000 angstrom (10 microns, thermal
infrared) — wider than any single spectrograph, narrower than a
data-entry slip. Pixels run to 100000, beyond the largest
detectors in service. Equivalent width is signed (emission
conventions differ by field, so Astrovault records the sign the
reduction reported and never flips it), FWHM and SNR are
positive milli-units, and redshift is integer micro-units
(z = 0.1 is 100000) computed exactly from observed over rest.

The speed of light is the exact SI value, 299792458 m/s. Doppler
velocities use the non-relativistic ``v = c * delta / lambda``
stated in the scope; at large redshift that overstates the
relativistic velocity, and payloads say so rather than quietly
switching formulae.
"""

from __future__ import annotations

LAMP_TYPES = ("ThAr", "Ne", "Ar", "Xe", "HgCd", "He")
LAMP_STATUSES = ("installed", "spare", "failed", "retired")
# Installed lamps may be shelved, fail, or retire; spares may be
# installed, found failed on the shelf, or retired unopened; a
# repaired failure returns to spare; retirement is terminal.
LAMP_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "installed": ("spare", "failed", "retired"),
    "spare": ("installed", "failed", "retired"),
    "failed": ("spare", "retired"),
    "retired": (),
}

# Where a lamp line came from: the declared reference catalogue
# seeded by ``lamp seed-lines`` (immutable once seeded, so a fit
# citing a reference line means the same wavelength forever), or
# a custom line an operator measured or adopted from a lamp atlas
# (editable and deletable, audited either way).
LAMP_LINE_SOURCES = ("reference", "custom")

SOLUTION_STATUSES = ("draft", "active", "superseded")
# Activation is handled atomically (the incumbent supersedes in
# the same transaction); these are the non-activation moves a
# plain status change may make.
SOLUTION_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "draft": ("superseded",),
    "active": ("superseded",),
    "superseded": (),
}

FEATURE_KINDS = ("emission", "absorption")

MIN_WAVELENGTH_MILLI_ANGSTROM = 100_000  # 100 angstrom, far UV
MAX_WAVELENGTH_MILLI_ANGSTROM = 100_000_000  # 100000 angstrom, 10 microns
MIN_PIXEL_MILLI = 0
MAX_PIXEL_MILLI = 100_000_000  # 100000 pixels
MIN_DEGREE = 1
MAX_DEGREE = 3
# A fit needs at least degree+1 distinct pixels; the cap keeps a
# pasted catalogue from becoming an unbounded exact-arithmetic job.
MAX_FIT_MATCHES = 500
COEFF_NANO_SCALE = 1_000_000_000
MAX_COEFF_NANO = 10**18
MAX_RMS_MILLI_ANGSTROM = 10_000_000

MIN_LIFETIME_HOURS = 1
MAX_LIFETIME_HOURS = 1_000_000
MAX_USAGE_MINUTES = 100_000  # one log entry: about 69 days of arc time
# A lamp at or past this share of its rated lifetime (basis
# points) is "near lifetime" in metrics and lamp payloads.
LAMP_NEAR_LIFETIME_BPS = 9000
MIN_RELATIVE_INTENSITY = 1
MAX_RELATIVE_INTENSITY = 10_000  # per-myriad of the strongest line

MAX_EQUIVALENT_WIDTH_MILLI_ANGSTROM = 10_000_000
MAX_FWHM_MILLI_ANGSTROM = 10_000_000
MAX_SNR_MILLI = 10_000_000
# Redshift micro-units: -0.5 (approaching) to z = 20 (deep field).
MIN_REDSHIFT_MICRO = -500_000
MAX_REDSHIFT_MICRO = 20_000_000
DEFAULT_IDENTIFY_TOLERANCE_MILLI_ANGSTROM = 2000
MAX_IDENTIFY_TOLERANCE_MILLI_ANGSTROM = 1_000_000
DEFAULT_IDENTIFY_LIMIT = 20
MAX_IDENTIFY_LIMIT = 200
DEFAULT_DRIFT_TOLERANCE_MILLI_ANGSTROM = 100
MAX_DRIFT_TOLERANCE_MILLI_ANGSTROM = 10_000_000
MAX_DRIFT_PIXELS = 50
DEFAULT_REDSHIFT_TOLERANCE_MICRO = 1000
MAX_REDSHIFT_TOLERANCE_MICRO = 1_000_000
MAX_REDSHIFT_FEATURES = 500

SPEED_OF_LIGHT_M_S = 299_792_458
