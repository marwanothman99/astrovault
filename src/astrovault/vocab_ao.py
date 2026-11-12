"""Declared vocabularies: adaptive optics, guide stars, laser safety.

Adaptive optics joins the network as declared hardware plus declared
performance, in the same exact-integer discipline as the rest of
Astrovault. An AO system states its deformable-mirror actuator count and
loop rate as whole numbers, because both are counts a vendor sheet
states exactly. Performance rows state Strehl ratio in basis points
(10000 is a perfect diffraction-limited core), residual wavefront
error in whole nanometres, seeing in milli-arcseconds, and guide-star
magnitude in milli-magnitudes, so a night's correction quality can be
compared across systems without a float anywhere near the record.
Wavelengths are whole nanometres: the sodium line at 589 nm, the
H band near 1650 nm, and the K band near 2200 nm are all exact
statements at that resolution, and finer spectral detail belongs to
the spectroscopy registry, not to a wavefront budget.

Guide stars are one registry with two kinds. A natural guide star
links a catalogue target and states its magnitude; a laser guide
star links the AO system whose laser creates it and states laser
power in tenths of a watt and wavelength in nanometres. The kind
decides which fields may be stated, and the schema repeats that
shape as a CHECK constraint, so a row cannot claim to be both a
star and a laser. Both kinds share the operational / maintenance /
offline lifecycle the network already uses for telescopes, antennas,
and arrays: for a natural star, maintenance means suspended pending
re-measurement of its magnitude, and offline means withdrawn from
the usable catalogue; for a laser it means the hardware states an
operator would expect. Recommissioning passes through maintenance,
never straight from offline to operational, so returning a laser to
the sky is a deliberate two-step act.

Laser safety vocabulary is deliberately small. A shutter event is
``opened`` or ``closed``; the current shutter state is derived from
the latest event, never stored, so it cannot disagree with the log.
An aircraft avoidance window is ``active`` or ``cancelled``; a
cancelled window stays on the record because the decision to stand
down and the decision to resume are both safety history. A
propagation session moves ``planned`` to ``approved`` to
``completed``, or is ``cancelled`` from either earlier state;
approval is segregated from the request, and completion is the
gated act that re-checks every safety condition at propagate time.

Why bounds are refusal boundaries
---------------------------------
Every bound below refuses a malformed statement before it can reach
the performance model: an actuator count beyond any built deformable
mirror, a loop rate beyond any real-time controller, a Strehl ratio
above perfection, a residual error larger than the wavelength it is
supposed to correct, a laser power beyond any guide-star laser. The
model arithmetic (Maréchal approximation, error-budget root-sum-
square, fitting-error scaling) is float only at the reporting
boundary, where it rounds to the stated integer unit and says so;
refusing nonsense at the boundary keeps that arithmetic free of
defensive branches.

Caps as operational statements
------------------------------
Session and propagation windows are capped at a day, avoidance
windows at a week. Those are not performance guesses: an AO session
longer than a day is a campaign, not a session, and its aggregates
would average away the very conditions a session record exists to
separate. An avoidance window longer than a week is a standing
restriction that should be re-declared with fresh reason, not a
single operator statement quietly covering a season.

Reading the bounds as physics
-----------------------------
The actuator ceiling admits the largest deformable mirrors ever
proposed for extremely large telescopes with an order of magnitude
to spare, while the loop-rate ceiling sits above the fastest
real-time controllers in service; both refuse the extra zero that
turns a vendor sheet into a different instrument. The residual
ceiling of a hundred microns is deliberately absurd as a corrected
wavefront -- it exists so a badly misaligned bench can still record
what it measured during commissioning, because a bound that refuses
honest bad news teaches operators to stop recording it. Magnitude
bounds span Sirius to the faintest star a wavefront sensor could
plausibly centroid on, and the laser power ceiling admits
kilowatt-class systems that do not exist yet, for the same reason:
bounds refuse malformed statements, not ambitious hardware.

Status words are shared on purpose
----------------------------------
Operational, maintenance, and offline mean the same thing for an AO
system, a guide star, a telescope, and a dish, so an operator who
learned the lifecycle anywhere in the network already knows it
here. The one place the vocabulary deliberately diverges is the
session lifecycle -- open, completed, cancelled -- because a session
is an interval, not hardware, and forcing it into hardware words
would make "offline session" a phrase somebody has to interpret at
3 a.m. Propagation likewise keeps its own planned / approved /
completed words, because approval is a safety act with its own
segregation rule and deserves vocabulary that says so.

Session and propagation duration caps
-------------------------------------
A session cap of one day refuses the end date typed a month late,
which would otherwise swallow a month of performance rows into one
aggregate. The avoidance cap of a week refuses the window declared
for an overflight but typed to cover a season. Both caps sit far
above any legitimate single declaration -- nobody propagates for a
day, and a longer restriction is declared as a sequence of windows
each with its own reason -- so hitting one always means a typing
error worth surfacing rather than a policy worth debating.

Why wavelength defaults only for sodium
---------------------------------------
The 589 nm default exists because sodium laser guide stars are the
overwhelmingly common case and the wavelength is a property of the
sodium D2 line, not a choice the operator makes nightly. Rayleigh
systems at 532 nm must state their wavelength, which is correct:
the less common declaration should be the explicit one, and a
Rayleigh star silently recorded at 589 would corrupt every
return-flux estimate built on the registry.

Error-budget terms follow the standard decomposition
-----------------------------------------------------
Fitting, temporal, measurement, aliasing, and anisoplanatism are
the terms every AO error budget in the literature carries, in the
order budgets are conventionally written. Declaring them in that
order means a budget transcribed from a design document maps line
for line, and the dominant-term tie-break -- earliest declared
term wins -- is deterministic rather than dictionary-order luck.

Wavefront-sensor kinds are a closed vocabulary
----------------------------------------------
Shack-Hartmann, pyramid, and curvature sensors cover the deployed
designs; a new kind arrives by extending the vocabulary in a
migration round, with its bounds and documentation, rather than as
free text that fragments every filter and report.

Bounds are inclusive at both ends
---------------------------------
A quantity exactly at its bound is accepted; the bound is the
largest or smallest legitimate statement, not the first illegitimate
one. Tests pin the boundary values so the convention cannot drift.

Propagation statuses name the safety workflow
--------------------------------------------
Planned, approved, completed, cancelled: each word is a stage a
safety officer recognises, and no stage can be skipped because the
domain checks the current status at every transition.

Session kinds include none explicitly
-------------------------------------
Engineering sessions state kind none rather than leaving the
question unanswered.

Loop-rate bounds refuse unit errors
-----------------------------------
Kilohertz typed as hertz is caught at declaration.

Statuses are shared words
-------------------------
Operational, maintenance, offline mean the same everywhere.
"""

from __future__ import annotations

WFS_KINDS = ("shack-hartmann", "pyramid", "curvature")
AO_STATUSES = ("operational", "maintenance", "offline")
AO_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "operational": ("maintenance", "offline"),
    "maintenance": ("operational", "offline"),
    # Recommissioning passes through maintenance on purpose.
    "offline": ("maintenance",),
}

GUIDE_STAR_KINDS = ("natural", "laser")
GUIDE_STAR_STATUSES = AO_STATUSES
GUIDE_STAR_TRANSITIONS = AO_TRANSITIONS
# A session may run open-loop on no guide star at all; the kind is
# stated even then so "none" is a declaration, not an omission.
SESSION_GUIDE_KINDS = ("natural", "laser", "none")
SESSION_STATUSES = ("open", "completed", "cancelled")

SHUTTER_EVENTS = ("opened", "closed")
AVOIDANCE_STATUSES = ("active", "cancelled")
PROPAGATION_STATUSES = ("planned", "approved", "completed", "cancelled")
BUDGET_STATUSES = ("active", "superseded")
BUDGET_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("superseded",),
    "superseded": ("active",),
}
# Error-budget terms in declared order; the order is also the
# dominant-term tie-break, so two equal terms name the earlier one.
BUDGET_TERMS = ("fitting", "temporal", "measurement", "aliasing", "anisoplanatism")

# Deformable-mirror actuators: a tip-tilt stage to a large ELT mirror.
MIN_ACTUATORS = 1
MAX_ACTUATORS = 100_000
# Loop rate in whole hertz: slow tip-tilt to fast extreme-AO loops.
MIN_LOOP_RATE_HZ = 1
MAX_LOOP_RATE_HZ = 20_000
# Strehl ratio in basis points; 10000 is perfection and the ceiling.
MIN_STREHL_BPS = 0
MAX_STREHL_BPS = 10_000
# Residual wavefront error and budget terms, whole nanometres.
MIN_RESIDUAL_NM = 0
MAX_RESIDUAL_NM = 100_000
MIN_TERM_NM = 0
MAX_TERM_NM = 100_000
# Seeing in milli-arcseconds, matching environmental readings.
MIN_SEEING_MILLI_ARCSEC = 1
MAX_SEEING_MILLI_ARCSEC = 10_000
# Guide-star magnitude in milli-magnitudes, Sirius-bright to faint.
MIN_MAGNITUDE_MILLI = -10_000
MAX_MAGNITUDE_MILLI = 30_000
# Laser power in tenths of a watt: 0.1 W to a kilowatt-class laser.
MIN_LASER_POWER_TENTHS_W = 1
MAX_LASER_POWER_TENTHS_W = 10_000
# Laser wavelength in nanometres; sodium guide stars sit at 589.
MIN_LASER_WAVELENGTH_NM = 200
MAX_LASER_WAVELENGTH_NM = 2_000
DEFAULT_LASER_WAVELENGTH_NM = 589
# Science wavelength for Strehl prediction: near-UV to mid-infrared.
MIN_WAVELENGTH_NM = 100
MAX_WAVELENGTH_NM = 20_000
# Window caps in minutes: a day for sessions/propagation, a week
# for an aircraft avoidance declaration.
MAX_SESSION_MINUTES = 1_440
MAX_PROPAGATION_MINUTES = 1_440
MAX_AVOIDANCE_MINUTES = 10_080
