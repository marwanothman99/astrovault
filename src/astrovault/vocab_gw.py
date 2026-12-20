"""Declared vocabularies: gravitational-wave events and follow-up.

Multi-messenger follow-up joins the network as declared events,
declared sky-map tiles, and declared counterpart candidates, in the
same exact-integer discipline as the rest of Astrovault. A
gravitational-wave event states its false-alarm rate in micro-events
per year (one per year is ``1000000``, one per century is ``10000``),
its network signal-to-noise ratio in milli-units, and its luminosity
distance and uncertainty in milli-megaparsecs, so a candidate alert
can be compared across observing runs without a float anywhere near
the record. Classification probabilities -- binary black hole,
binary neutron star, neutron-star/black-hole, and terrestrial --
are basis points, and their sum may fall short of 10000: the
remainder is probability the alert pipeline did not assign to any
declared class, stated as a derived residual rather than silently
spread over the classes it did name. ``has_remnant_bps`` is the
probability that matter remains outside the final compact object,
the quantity that decides whether electromagnetic follow-up is
worth interrupting a night for. Localisation area is tenths of a
square degree, matching the precision alert circulars actually
state.

An event moves ``candidate`` to ``confirmed`` or ``retracted``; a
confirmed event may fall back to ``candidate`` when later analysis
weakens it, and a retracted event may be reinstated to
``candidate`` when the retraction itself is withdrawn. Retraction
is not deletion: tiles, candidates, and campaigns declared against
the event stay on the record, because telescope time spent chasing
a retracted candidate is still time the network spent.

Sky-map tiles are the discrete form of a localisation: a centre, a
radius in tenths of a degree, and the probability mass inside it in
basis points. Active tiles for one event may not claim more than
10000 basis points between them. A tile superseded by a revised
sky map leaves the active set without leaving the record, so a
coverage report from last night can still be explained tomorrow.
Tile probability density -- mass per square degree -- is what the
tiling planner ranks by, because a small tile holding much
probability is worth a pointing before a large tile holding the
same mass spread thin.

Counterpart candidates link a catalogue target and/or a transient
event to a gravitational-wave event, with an offset from the
localisation in tenths of an arcminute, an optional magnitude in
milli-magnitudes, a host-galaxy name as free text, and the vetting
inputs: when the candidate was first detected, the host distance
when known, the distance-consistency tolerance in basis points of
the event distance, and a fading rate in milli-magnitudes per day
(positive is fading, negative is brightening, absent is unmeasured
rather than zero). The candidate lifecycle is ``candidate`` to
``confirmed`` or ``rejected``; a rejected candidate may return to
``candidate`` when new data arrives, and a confirmed candidate may
still be rejected, because confirmation is a working judgement, not
a publication.

Follow-up campaigns gather the response to one event: telescopes
assigned, observing runs linked, a target covered probability in
basis points, and the planned/active/completed/cancelled lifecycle
other campaigns in the network already use. A completed campaign
may reopen to active when a revised sky map sends telescopes back
out; a cancelled campaign may return to planned.

Why bounds are refusal boundaries
---------------------------------
Every bound below refuses a malformed statement before it can reach
the coverage arithmetic: a false-alarm rate beyond a thousand per
year is a unit error, a signal-to-noise ratio of zero is not a
detection, a localisation area larger than the whole sky
(41253 square degrees) is a transcription error, and a tile radius
past 180 degrees describes more than a hemisphere. Bounds are
inclusive at both ends; a quantity exactly at its bound is the
largest legitimate statement, not the first illegitimate one.

Caps as operational statements
------------------------------
A tiling block is capped at a day and a plan at a thousand blocks:
a longer block is a campaign, not a pointing, and a plan needing
more blocks than that is a survey program, which the survey
registry already models. The minimum-altitude bound stops at the
zenith for the same reason a declination stops at the pole.

Classification order is declared order
--------------------------------------
Binary black hole, binary neutron star, neutron-star/black-hole,
terrestrial: the order alert pipelines conventionally write, and
the dominant-classification tie-break, so two equal probabilities
name the earlier class deterministically rather than by dictionary
luck.
Defaults are operational choices
--------------------------------
Three defaults carry operational meaning and are stated here
rather than buried in callers. The campaign target defaults to
ninety percent because that is the credible region a complete
search claims. The distance tolerance defaults to thirty
percent of the event distance because host catalogues and alert
distances disagree at that scale on a good night, and a tighter
default would reject true hosts for catalogue noise. The plan
block defaults to thirty minutes because that is the shortest
visit that vets a candidate to the magnitudes that matter,
and the plan cap of a thousand blocks stops a tiling request
from becoming an unreviewed survey. Each default is a starting
point an operator may override per declaration; none is a
physical constant, and the record always stores the value
actually used.

"""

from __future__ import annotations

GW_STATUSES = ("candidate", "confirmed", "retracted")
GW_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "candidate": ("confirmed", "retracted"),
    "confirmed": ("candidate", "retracted"),
    # A withdrawn retraction reinstates the candidate, audited.
    "retracted": ("candidate",),
}

# Classification classes in declared order; the order is also the
# dominant-classification tie-break.
GW_CLASSES = ("bbh", "bns", "nsbh", "terrestrial")
GW_CLASS_COLUMNS = tuple(f"prob_{name}_bps" for name in GW_CLASSES)

TILE_STATUSES = ("active", "superseded")
TILE_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "active": ("superseded",),
    "superseded": ("active",),
}

COUNTERPART_STATUSES = ("candidate", "confirmed", "rejected")
COUNTERPART_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "candidate": ("confirmed", "rejected"),
    "confirmed": ("rejected",),
    "rejected": ("candidate",),
}

CAMPAIGN_STATUSES = ("planned", "active", "completed", "cancelled")
CAMPAIGN_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "planned": ("active", "cancelled"),
    "active": ("completed", "cancelled"),
    "completed": ("active",),
    "cancelled": ("planned",),
}

# False-alarm rate in micro-events per year: 0 to 1000 per year.
MIN_FALSE_ALARM_MICRO_PER_YEAR = 0
MAX_FALSE_ALARM_MICRO_PER_YEAR = 1_000_000_000
# Network SNR in milli-units: a threshold detection to an extreme one.
MIN_SNR_MILLI = 1
MAX_SNR_MILLI = 1_000_000
# Luminosity distance and uncertainty in milli-megaparsecs.
MIN_DISTANCE_MPC_MILLI = 1
MAX_DISTANCE_MPC_MILLI = 100_000_000
MIN_DISTANCE_UNCERTAINTY_MPC_MILLI = 0
MAX_DISTANCE_UNCERTAINTY_MPC_MILLI = 100_000_000
# Probabilities in basis points; 10000 is certainty and the ceiling.
MIN_PROBABILITY_BPS = 0
MAX_PROBABILITY_BPS = 10_000
# Localisation area in tenths of a square degree; the whole sky is
# 41253 square degrees, so 412530 tenths is the physical ceiling.
MIN_AREA_SQ_DEG_TENTHS = 1
MAX_AREA_SQ_DEG_TENTHS = 412_530
# Tile radius and field-of-view radius in tenths of a degree.
MIN_RADIUS_DEG_TENTHS = 1
MAX_RADIUS_DEG_TENTHS = 1_800
# A declared tile claims at least one basis point of probability.
MIN_TILE_PROBABILITY_BPS = 1
# Counterpart offset in tenths of an arcminute, to the antipode.
MIN_OFFSET_ARCMIN_TENTHS = 0
MAX_OFFSET_ARCMIN_TENTHS = 108_000
# Counterpart magnitude in milli-magnitudes, bright to faint.
MIN_MAGNITUDE_MILLI = -10_000
MAX_MAGNITUDE_MILLI = 30_000
# Host distance in milli-megaparsecs, as the event distance.
MIN_HOST_DISTANCE_MPC_MILLI = 1
MAX_HOST_DISTANCE_MPC_MILLI = 100_000_000
# Distance-consistency tolerance in basis points of event distance.
MIN_TOLERANCE_BPS = 0
MAX_TOLERANCE_BPS = 10_000
DEFAULT_TOLERANCE_BPS = 3_000
# Fading rate in milli-magnitudes per day; negative is brightening.
MIN_FADING_MILLI_PER_DAY = -10_000
MAX_FADING_MILLI_PER_DAY = 10_000
# Campaign and tiling target covered probability in basis points.
MIN_TARGET_PROBABILITY_BPS = 1
MAX_TARGET_PROBABILITY_BPS = 10_000
DEFAULT_TARGET_PROBABILITY_BPS = 9_000
# Tiling plan shape: one block at most a day, at most 1000 blocks.
MIN_BLOCK_MINUTES = 1
MAX_BLOCK_MINUTES = 1_440
DEFAULT_BLOCK_MINUTES = 30
MIN_PLAN_BLOCKS = 1
MAX_PLAN_BLOCKS = 1_000
DEFAULT_PLAN_BLOCKS = 100
# Minimum altitude for the observable filter, tenths of a degree.
MIN_ALTITUDE_DEG_TENTHS = 0
MAX_ALTITUDE_DEG_TENTHS = 900
DEFAULT_MIN_ALTITUDE_DEG_TENTHS = 200
