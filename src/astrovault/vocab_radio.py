"""Declared vocabularies: antennas, arrays, radio observing, RFI.

Radio interferometry joins the network as declared hardware plus
declared observing, in the same exact-integer discipline as the
rest of Astrovault. An antenna states its dish diameter in
milli-metres and its position as local east/north/up offsets in
milli-metres. The offsets live in one common local frame per
array -- the frame the operator surveyed them in -- because a
baseline is a difference of positions, and a difference is only
meaningful when both ends share an origin and axes. Antennas at
different sites may still form one array (very-long-baseline
work does exactly that), but then the operator states every
position in the array's common frame; the site on the antenna
row says where the dish physically stands, not which frame its
coordinates were surveyed in. That distinction is documented
rather than hidden, because silently mixing per-site frames
would manufacture baselines that do not exist.

Frequencies are integer milli-megahertz (kilohertz), so the
hydrogen line at 1420.406 MHz and a 5 GHz continuum band are
both exact statements. Bandwidth shares the unit, which makes
the band-edge arithmetic exact: the doubled edges
``2*frequency - bandwidth`` and ``2*frequency + bandwidth``
never need a fractional milli-megahertz. Integration is whole
minutes, the network's time unit. Sensitivity inputs are exact
too: system equivalent flux density in milli-janskys, noise
targets in micro-janskys, and RFI strength in tenths of a
decibel. Trigonometry, square roots, and the radiometer
equation are float only at the reporting boundary, where they
round to the stated integer unit and say so.

Lifecycles are declarations beside the vocabularies. An offline
antenna returns through maintenance, never straight to
operational, so recommissioning is a deliberate two-step act.
A failed radio observation may be rescheduled; a completed one
may not, because completion is the statement that the data
exist. RFI events reopen when interference returns after a
mitigation that did not hold.
Why bounds are refusal boundaries
---------------------------------
Every bound below refuses a malformed statement before it can
reach the geometry: a dish wider than any built aperture, a
position offset beyond an Earth diameter, a frequency above a
terahertz, a bandwidth wider than twice its centre frequency
(which would push the lower band edge through zero). Refusing
at the boundary keeps the baseline, uv, and sensitivity
arithmetic free of defensive branches, and the schema CHECK
constraints repeat the same bounds so a hand-edited row cannot
store what the domain would refuse.

Vocabulary choices
------------------
Mount words describe how a dish tracks, not who built it:
alt-az for the common two-axis mount, equatorial for a polar
axis, transit for a dish that drifts through the meridian,
and fixed for an aperture that does not move at all. RFI
sources are the categories an operator can act on -- a
satellite pass is scheduled around, a radar is negotiated
with, mobile and power-line interference are hunted with a
direction finder, vehicles and local equipment are switched
off or shielded -- and unknown is an honest category, not a
failure, because recording an unattributed event promptly
beats waiting for attribution while the evidence cools. The
status words reuse the network's existing lifecycle language
where the meaning matches, so an operator who knows what
offline means for a telescope already knows it for a dish.

Caps as operational statements
------------------------------
The array membership cap and the uv sample cap are not
performance guesses; they are statements about what one
command may ask. An array beyond five hundred dishes is a
different instrument class whose coverage arithmetic belongs
in a batch pipeline, and an hour-angle grid finer than the
sample cap is imaging, not reporting. Refusing beyond the
caps, with the numbers named, keeps every radio command
interactive and every refusal explainable to the operator
who hit it. Grid size is bounded for the same reason: the
filling factor is a comparison metric, and an unbounded grid
would let two reports of the same array disagree by
parameter choice alone.

Reading bounds as physics
-------------------------
The frequency ceiling sits at a terahertz because beyond it
the instrument is a submillimetre telescope wearing radio
vocabulary, and its operations belong with the optical and
infrared registries. The diameter ceiling admits the largest
fixed apertures ever built with margin, while the position
bound admits any terrestrial baseline; both refuse the extra
zero that turns a survey into a different planet. Strength
bounds span the range a receiver reports without saturating
its own scale. None of these numbers is a measurement; each
is a prior statement about what the network will believe,
reviewed here rather than discovered in a failed report.
"""

from __future__ import annotations

ANTENNA_MOUNTS = ("alt-az", "equatorial", "transit", "fixed")
ANTENNA_STATUSES = ("operational", "maintenance", "offline")
ANTENNA_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "operational": ("maintenance", "offline"),
    "maintenance": ("operational", "offline"),
    # Recommissioning passes through maintenance on purpose.
    "offline": ("maintenance",),
}

ARRAY_STATUSES = ("operational", "maintenance", "offline")
ARRAY_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "operational": ("maintenance", "offline"),
    "maintenance": ("operational", "offline"),
    "offline": ("maintenance",),
}

OBSERVATION_STATUSES = ("scheduled", "observing", "completed", "failed", "cancelled")
OBSERVATION_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "scheduled": ("observing", "cancelled"),
    "observing": ("completed", "failed", "cancelled"),
    "completed": (),
    # A failed or cancelled observation may be rescheduled.
    "failed": ("scheduled",),
    "cancelled": ("scheduled",),
}

RFI_SOURCES = (
    "satellite",
    "radar",
    "mobile",
    "power-line",
    "vehicle",
    "local-equipment",
    "unknown",
)
RFI_STATUSES = ("open", "mitigated")
RFI_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("mitigated",),
    "mitigated": ("open",),
}

# Dish diameter: 0.1 m test antennas to a 600 m fixed aperture.
MIN_DIAMETER_MILLI_M = 100
MAX_DIAMETER_MILLI_M = 600_000
# ENU offsets in the array frame: 20,000 km each way covers any
# terrestrial baseline with room to spare and refuses typos.
MIN_POSITION_MILLI_M = -20_000_000_000
MAX_POSITION_MILLI_M = 20_000_000_000
# Frequency and bandwidth in milli-MHz: 1 MHz to 1 THz.
MIN_FREQUENCY_MILLI_MHZ = 1_000
MAX_FREQUENCY_MILLI_MHZ = 1_000_000_000
MIN_BANDWIDTH_MILLI_MHZ = 1
MAX_BANDWIDTH_MILLI_MHZ = 1_000_000_000
MIN_INTEGRATION_MINUTES = 1
MAX_INTEGRATION_MINUTES = 10_080
# SEFD in milli-janskys: a thousandth of a jansky to a megajansky.
MIN_SEFD_MILLI_JY = 1
MAX_SEFD_MILLI_JY = 1_000_000_000
MIN_TARGET_RMS_MICRO_JY = 1
MAX_TARGET_RMS_MICRO_JY = 1_000_000_000_000
POLARISATIONS = (1, 2)
# RFI strength in tenths of a decibel, -100 dB to +200 dB.
MIN_STRENGTH_DB_TENTHS = -1_000
MAX_STRENGTH_DB_TENTHS = 2_000
# Declination and latitude in milli-degrees for uv geometry.
MIN_DECLINATION_MILLI_DEG = -90_000
MAX_DECLINATION_MILLI_DEG = 90_000
MIN_LATITUDE_MILLI_DEG = -90_000
MAX_LATITUDE_MILLI_DEG = 90_000
# Hour angle in milli-hours, twelve hours either side of transit.
MIN_HOUR_ANGLE_MILLI_HOURS = -12_000
MAX_HOUR_ANGLE_MILLI_HOURS = 12_000
MIN_HOUR_ANGLE_STEP_MILLI_HOURS = 1
MAX_HOUR_ANGLE_STEP_MILLI_HOURS = 24_000
# Coverage grid: cells per axis for the filling-factor occupancy.
MIN_GRID_SIZE = 4
MAX_GRID_SIZE = 512
DEFAULT_GRID_SIZE = 64
# Work caps so one coverage report stays a report, not a batch job.
MAX_UV_SAMPLES = 721
MAX_ARRAY_ANTENNAS = 512
# Channel width for spectral-line velocity resolution, milli-MHz.
MIN_CHANNEL_MILLI_MHZ = 1
MAX_CHANNEL_MILLI_MHZ = 1_000_000_000
