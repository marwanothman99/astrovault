"""Multi-messenger quantity plumbing and deterministic vetting.

The scaled-quantity contract itself -- decimal-or-exact spellings,
unknown-field refusal, decimal echoes -- lives in
``exact_quantities``, shared with radio and adaptive optics. What
remains here is what only gravitational-wave follow-up states:
which quantities an event declaration carries and their bounds,
the classification-probability sum rule, tile area and probability
density, and the counterpart vetting score.

The counterpart vetting score lives in ``gw_vetting`` beside the
candidate registry that consumes it; this module keeps the event
and tile quantity contract.

Tile area is the flat-sky circle ``pi * radius^2`` in tenths of a
square degree, rounded half-even; it is an approximation named in
every payload that carries it, because a tile is a probability
region, not a surveyed field, and spherical excess at tile radii
is smaller than the rounding the alert itself stated. Probability
density is basis points per square degree in milli-units, floored
so a tile never rounds up into a density it does not hold; the
tiling planner compares densities as exact fractions of
probability over squared radius, where pi cancels, so the floored
echo never decides an ordering.

Classification residuals are stated, not spread
-----------------------------------------------
When the four class probabilities sum below 10000, the remainder
is reported as ``unclassified_bps``. Normalising the classes to
10000 would invent confidence the pipeline did not state and make
two alerts with different residuals indistinguishable. The
astrophysical probability is the sum of the three compact-binary
classes; terrestrial probability is reported as stated, so a
reader can see both the chance the event is real and the chance
it is the kind of real that leaves a remnant.

Percent echoes trim trailing zeroes
-----------------------------------
A probability of 6000 basis points echoes as "60", not "60.00",
matching how operators write it, while 6050 echoes as "60.5". The
echo is exact at every resolution; trimming only removes zeroes
that carry no information.

Quantity fields are declared once
---------------------------------
The event quantity field tuple names every spelling a declaration
or correction may state, so an unknown field is refused by name
instead of silently recording a default the operator never chose.
Worked example: one alert, stated exactly
-----------------------------------------
A binary neutron star alert at forty megaparsecs with eight
megaparsecs of uncertainty, ninety percent binary neutron star,
five percent terrestrial, eighty percent has-remnant, and a
localisation of one hundred twenty square degrees is stated as
distance 40000 milli-megaparsecs, uncertainty 8000, class
probabilities 9000 and 500 basis points, remnant 8000, and
area 1200 tenths. The residual five percent is unclassified,
stated rather than spread. A tile claiming thirty percent in a
one-degree radius has density thirty percent per square degree
before the flat-sky area rounding, and outranks a forty percent
tile spread over a two-degree radius, whose density is ten.
Those two comparisons -- residual stated, density over mass
for pointing order -- are the whole quantity discipline in
miniature, and every report in the subsystem derives from the
integers above without a float deciding anything.

"""

from __future__ import annotations

import math
from fractions import Fraction
from typing import Any

from astrovault import validation_numbers as vn
from astrovault import vocab_gw as vg
from astrovault.coordinates import enrich_sky_position
from astrovault.errors import refuse, state
from astrovault.exact_quantities import echo_scaled, format_bps_percent, scaled_quantity, stated
from astrovault.store import Row, Store

EVENT_QUANTITY_FIELDS = (
    "false_alarm_rate_per_year",
    "false_alarm_rate_micro_per_year",
    "network_snr",
    "network_snr_milli",
    "distance_mpc",
    "distance_mpc_milli",
    "distance_uncertainty_mpc",
    "distance_uncertainty_mpc_milli",
    "prob_bbh_percent",
    "prob_bbh_bps",
    "prob_bns_percent",
    "prob_bns_bps",
    "prob_nsbh_percent",
    "prob_nsbh_bps",
    "prob_terrestrial_percent",
    "prob_terrestrial_bps",
    "has_remnant_percent",
    "has_remnant_bps",
    "localisation_area_sq_deg",
    "localisation_area_sq_deg_tenths",
)


def require_event_accepting(store: Store, gw_event_code: str, noun: str) -> Row:
    """The event, refused when retracted: history stands, nothing new joins it."""
    event = store.fetch("gw_events", gw_event_code, "gw_event")
    if event["status"] == "retracted":
        raise state(
            "gw_event_retracted", f"gw event {gw_event_code} is retracted; it takes no new {noun}"
        )
    return event


def probability_quantity(
    quantities: dict[str, Any], name: str, *, default: int | None = None
) -> int:
    """One basis-point probability from percent or exact spelling."""
    return scaled_quantity(
        quantities,
        f"{name}_percent",
        f"{name}_bps",
        (vg.MIN_PROBABILITY_BPS, vg.MAX_PROBABILITY_BPS),
        vn.parse_percent_bps,
        default=default,
    )


def event_quantities(quantities: dict[str, Any], *, partial: bool) -> dict[str, int]:
    """Resolved event quantities; partial states only given fields.

    A full declaration requires the false-alarm rate, SNR, distance,
    and localisation area, and defaults the classification and
    remnant probabilities and the distance uncertainty to zero. A
    correction resolves only the quantities it states, so an
    unstated field is left unchanged rather than reset.
    """
    far = (vg.MIN_FALSE_ALARM_MICRO_PER_YEAR, vg.MAX_FALSE_ALARM_MICRO_PER_YEAR)
    snr = (vg.MIN_SNR_MILLI, vg.MAX_SNR_MILLI)
    dist = (vg.MIN_DISTANCE_MPC_MILLI, vg.MAX_DISTANCE_MPC_MILLI)
    unc = (vg.MIN_DISTANCE_UNCERTAINTY_MPC_MILLI, vg.MAX_DISTANCE_UNCERTAINTY_MPC_MILLI)
    area = (vg.MIN_AREA_SQ_DEG_TENTHS, vg.MAX_AREA_SQ_DEG_TENTHS)
    specs = (
        (
            "false_alarm_rate_micro_per_year",
            "false_alarm_rate_per_year",
            far,
            vn.parse_decimal_micro,
            None,
        ),
        ("network_snr_milli", "network_snr", snr, vn.parse_decimal_milli, None),
        ("distance_mpc_milli", "distance_mpc", dist, vn.parse_decimal_milli, None),
        (
            "distance_uncertainty_mpc_milli",
            "distance_uncertainty_mpc",
            unc,
            vn.parse_decimal_milli,
            0,
        ),
        (
            "localisation_area_sq_deg_tenths",
            "localisation_area_sq_deg",
            area,
            vn.parse_decimal_tenths,
            None,
        ),
    )
    resolved: dict[str, int] = {}
    for column, text_name, bounds, parser, default in specs:
        if partial and not stated(quantities, text_name, column):
            continue
        resolved[column] = scaled_quantity(
            quantities, text_name, column, bounds, parser, default=default
        )
    for stem in (*(f"prob_{name}" for name in vg.GW_CLASSES), "has_remnant"):
        if partial and not stated(quantities, f"{stem}_percent", f"{stem}_bps"):
            continue
        resolved[f"{stem}_bps"] = probability_quantity(quantities, stem, default=0)
    return resolved


def check_probability_sum(values: dict[str, Any]) -> int:
    """Classification sum, refused above 10000 basis points."""
    total = sum(int(values[column]) for column in vg.GW_CLASS_COLUMNS)
    if total > vg.MAX_PROBABILITY_BPS:
        raise refuse(
            "probability_sum_exceeded",
            f"classification probabilities sum to {total} bps, above 10000",
        )
    return total


def dominant_classification(values: dict[str, Any]) -> tuple[str, int]:
    """Largest class probability; declared order breaks ties."""
    best_name, best_bps = vg.GW_CLASSES[0], int(values[vg.GW_CLASS_COLUMNS[0]])
    for name, column in zip(vg.GW_CLASSES[1:], vg.GW_CLASS_COLUMNS[1:], strict=True):
        if int(values[column]) > best_bps:
            best_name, best_bps = name, int(values[column])
    return best_name, best_bps


_EVENT_ECHOES = {
    "false_alarm_rate_micro_per_year": ("false_alarm_rate_per_year", vn.format_micro),
    "network_snr_milli": ("network_snr", vn.format_milli),
    "distance_mpc_milli": ("distance_mpc", vn.format_milli),
    "distance_uncertainty_mpc_milli": ("distance_uncertainty_mpc", vn.format_milli),
    "localisation_area_sq_deg_tenths": ("localisation_area_sq_deg", vn.format_tenths),
    "has_remnant_bps": ("has_remnant_percent", format_bps_percent),
}


def enrich_gw_event(row: Row) -> Row:
    """Decimal echoes and derived classification figures, in place."""
    echo_scaled(row, _EVENT_ECHOES)
    for name, column in zip(vg.GW_CLASSES, vg.GW_CLASS_COLUMNS, strict=True):
        row[f"prob_{name}_percent"] = format_bps_percent(int(row[column]))
    total = sum(int(row[column]) for column in vg.GW_CLASS_COLUMNS)
    dominant, dominant_bps = dominant_classification(row)
    row["classification_probability_bps"] = total
    row["unclassified_bps"] = vg.MAX_PROBABILITY_BPS - total
    row["astrophysical_bps"] = total - int(row["prob_terrestrial_bps"])
    row["dominant_classification"] = dominant
    row["dominant_probability_bps"] = dominant_bps
    return row


def tile_area_sq_deg_tenths(radius_deg_tenths: int) -> int:
    """Flat-sky circle area in tenths of a square degree, half-even."""
    area_tenths = math.pi * radius_deg_tenths * radius_deg_tenths / 10.0
    return vn.round_half_even_fraction(Fraction(area_tenths).limit_denominator(10**9))


def tile_density_fraction(probability_bps: int, radius_deg_tenths: int) -> Fraction:
    """Exact density ranking key: probability over squared radius.

    Pi and the tenths scale cancel between tiles, so ordering by
    this fraction is ordering by true probability density, with no
    float and no floored echo deciding a close call.
    """
    return Fraction(probability_bps, radius_deg_tenths * radius_deg_tenths)


def enrich_tile(row: Row) -> Row:
    """Sky-position echoes, area, and floored probability density."""
    enrich_sky_position(row)
    radius = int(row["radius_deg_tenths"])
    probability = int(row["probability_bps"])
    area_tenths = tile_area_sq_deg_tenths(radius)
    row["radius_deg"] = vn.format_tenths(radius)
    row["probability_percent"] = format_bps_percent(probability)
    row["area_sq_deg_tenths"] = area_tenths
    row["area_approximation"] = "flat-sky circle pi*radius^2"
    # Milli basis points per square degree, floored.
    row["probability_density_milli_bps_per_sq_deg"] = (
        probability * 10_000 // area_tenths if area_tenths else 0
    )
    return row
