"""Credible regions from declared sky-map tiles.

The credible region is the smallest set of highest-probability
tiles whose claimed mass reaches a stated threshold -- 50 and 90
percent by convention, the numbers alert circulars quote. Tiles
rank by probability descending, code ascending, so equal-mass
tiles enter in a deterministic order and two runs of the report
on the same registry name the same tiles. Cumulative probability
is exact integer basis points; the tile that crosses the
threshold is included whole, because a tile is a pointing, not a
divisible fluid, and the report states the cumulative mass
actually reached beside the threshold it crossed.

When the active tiles claim less than the threshold, the credible
region cannot be stated: the report says so with null tile counts
and exits partial at the CLI, rather than quietly renaming the
whole map a 90 percent region. The unmapped residual -- certainty
minus claimed mass -- is always stated, because a map claiming
60 percent of the probability has a different follow-up meaning
than one claiming 99.

Area sums the flat-sky circle areas of the region's tiles, the
same named approximation tile payloads carry. Overlapping tiles
double-count their overlap in that sum; the area is a planning
figure for how much sky the pointings cover, not a union
measurement, and the payload names the approximation so nobody
quotes it as one.

Why ranking is by mass, not density
-----------------------------------
A credible region answers "where is the source, with stated
confidence", so mass decides membership. Density decides the
order telescopes visit, which is the tiling planner's question,
in ``skymap_plan``. Keeping the two rankings in two reports keeps
each answer honest about the question it answered.
Choosing between the two regions
--------------------------------
The fifty percent region is the quick-look footprint: the
smallest set of tiles a single telescope can plausibly sweep
before the counterpart fades, and the region whose area tells
the duty astronomer whether the alert is a one-field or a
many-field problem. The ninety percent region is the
completeness contract: a campaign that covers it can state
that the source was inside the searched sky with the stated
confidence, and a non-detection inside it constrains the
counterpart luminosity honestly. Reporting both, always, stops
the convenient region from being quoted as the complete one.
When the ninety percent region cannot be stated at all, the
report is partial and says so, because the map itself -- not
the telescopes -- is what fell short.

Records are the audit of the ranking
-----------------------------------
The ranked records page beside the regions so an operator can
see exactly which tile crossed each threshold and what the
cumulative mass was before it. That matters when a revised map
moves a tile across the boundary: the difference between two
nights' regions is one tile's rank, visible in the records,
rather than a region that silently changed membership. Paging
never changes the regions themselves, which are computed over
the whole active set before any page is cut.

"""

from __future__ import annotations

from typing import Any

from astrovault import validation_text as vt
from astrovault.registry_list import page_bounds
from astrovault.skymap_tiles import active_tiles
from astrovault.store import Row, Store

CREDIBLE_THRESHOLDS_BPS = (5_000, 9_000)


def ranked_tiles(tiles: list[Row]) -> list[Row]:
    """Active tiles by probability descending, code ascending."""
    return sorted(tiles, key=lambda tile: (-int(tile["probability_bps"]), str(tile["code"])))


def credible_region(tiles: list[Row], threshold_bps: int) -> dict[str, Any]:
    """Smallest highest-mass prefix reaching ``threshold_bps``.

    ``tiles`` are enriched active-tile rows. When the claimed mass
    falls short, ``tiles_needed`` is null and ``reached`` is false;
    the cumulative figures still state what the whole map claims.
    """
    ranked = ranked_tiles(tiles)
    cumulative = 0
    area_tenths = 0
    codes: list[str] = []
    for tile in ranked:
        if cumulative >= threshold_bps:
            break
        cumulative += int(tile["probability_bps"])
        area_tenths += int(tile["area_sq_deg_tenths"])
        codes.append(str(tile["code"]))
    reached = cumulative >= threshold_bps
    return {
        "threshold_bps": threshold_bps,
        "reached": reached,
        "tiles_needed": len(codes) if reached else None,
        "tile_codes": codes if reached else [],
        "cumulative_probability_bps": cumulative,
        "area_sq_deg_tenths": area_tenths if reached else None,
        "area_approximation": "flat-sky circle pi*radius^2, overlaps double-counted",
    }


def coverage_report(
    store: Store, gw_event_code: str, *, limit: int = 100, offset: int = 0
) -> dict[str, Any]:
    """Cumulative tile coverage and 50/90 percent credible regions.

    ``ok`` is true when the 90 percent credible region can be
    stated; the CLI exits partial while it cannot. Records page
    the ranked tiles with their cumulative probability.
    """
    gw_event_code = vt.require_code(gw_event_code, "gw_event_code")
    store.fetch("gw_events", gw_event_code, "gw_event")
    limit, offset = page_bounds(limit, offset)
    tiles = active_tiles(store, gw_event_code)
    ranked = ranked_tiles(tiles)
    total_bps = sum(int(tile["probability_bps"]) for tile in ranked)
    records: list[dict[str, Any]] = []
    cumulative = 0
    for rank, tile in enumerate(ranked, start=1):
        cumulative += int(tile["probability_bps"])
        records.append(
            {
                "rank": rank,
                "code": tile["code"],
                "probability_bps": int(tile["probability_bps"]),
                "cumulative_probability_bps": cumulative,
                "radius_deg_tenths": int(tile["radius_deg_tenths"]),
                "area_sq_deg_tenths": int(tile["area_sq_deg_tenths"]),
                "ra_deg": tile["ra_deg"],
                "dec_deg": tile["dec_deg"],
            }
        )
    credible_50, credible_90 = (credible_region(tiles, t) for t in CREDIBLE_THRESHOLDS_BPS)
    return {
        "gw_event_code": gw_event_code,
        "active_tiles": len(ranked),
        "total_probability_bps": total_bps,
        "unmapped_probability_bps": 10_000 - total_bps,
        "credible_50": credible_50,
        "credible_90": credible_90,
        "records": records[offset : offset + limit],
        "total": len(records),
        "ok": bool(credible_90["reached"]),
    }
