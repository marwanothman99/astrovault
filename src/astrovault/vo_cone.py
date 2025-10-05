"""Cone search over catalogue targets.

The search is two-stage: a declination band and (away from the
poles) a right-ascension interval filter in SQL, then an exact
great-circle separation post-filter in Python. The RA interval
wraps across 0h, and a circle reaching either pole drops the RA
filter entirely, since every RA is then within reach — the two
edge cases a naive ``ra BETWEEN`` gets wrong. Classification
subjects carry no position in Astrovault, so targets are the cone
searchable catalogue; ``CONTAINS`` in ADQL covers the same sky
through the query layer.

Results sort by separation then code, page with ``limit``/``offset``
against the full ``total``, and carry ``separation_deg`` per record.
Only active targets are exposed, as in every VO view.
"""

from __future__ import annotations

import math

from astrovault.astro import angular_separation_degrees
from astrovault.errors import refuse
from astrovault.registry_common import MAX_PAGE_SIZE
from astrovault.store import Row, Store
from astrovault.validation_numbers import require_float, require_int
from astrovault.vo_catalogue import get_table, resolve_as_of
from astrovault.vo_query import SEPARATION_EPSILON_DEG

# Literal candidate queries per RA-interval shape; every value bound.
# Rows are projected to the catalogue columns before returning.
_CANDIDATES_PLAIN = (
    "SELECT * FROM targets WHERE status = 'active' "
    "AND dec_deg BETWEEN ? AND ? AND ra_deg BETWEEN ? AND ?"
)
_CANDIDATES_WRAP = (
    "SELECT * FROM targets WHERE status = 'active' "
    "AND dec_deg BETWEEN ? AND ? AND (ra_deg >= ? OR ra_deg <= ?)"
)
_CANDIDATES_POLAR = "SELECT * FROM targets WHERE status = 'active' AND dec_deg BETWEEN ? AND ?"

SEPARATION_COLUMN: Row = {
    "name": "separation_deg",
    "datatype": "double",
    "unit": "deg",
    "ucd": "pos.angDistance",
    "description": "angular separation from the cone centre",
}


def _candidates(store: Store, ra_deg: float, dec_deg: float, radius_deg: float) -> list[Row]:
    dec_low = max(-90.0, dec_deg - radius_deg)
    dec_high = min(90.0, dec_deg + radius_deg)
    if dec_deg - radius_deg <= -90.0 or dec_deg + radius_deg >= 90.0:
        return store.query(_CANDIDATES_POLAR, (dec_low, dec_high))
    # Widest RA extent of the circle, reached off the centre declination.
    ratio = math.sin(math.radians(radius_deg)) / math.cos(math.radians(dec_deg))
    half_width = math.degrees(math.asin(min(1.0, ratio))) + SEPARATION_EPSILON_DEG
    ra_low, ra_high = ra_deg - half_width, ra_deg + half_width
    if ra_low < 0.0:
        return store.query(_CANDIDATES_WRAP, (dec_low, dec_high, ra_low + 360.0, ra_high))
    if ra_high >= 360.0:
        return store.query(_CANDIDATES_WRAP, (dec_low, dec_high, ra_low, ra_high - 360.0))
    return store.query(_CANDIDATES_PLAIN, (dec_low, dec_high, ra_low, ra_high))


def cone_search(
    store: Store,
    *,
    ra_deg: float,
    dec_deg: float,
    radius_deg: float,
    limit: int = 100,
    offset: int = 0,
    as_of: str | None = None,
) -> dict[str, object]:
    """Active targets within ``radius_deg`` of the centre, nearest first."""
    centre_ra = require_float(ra_deg, "ra_deg", minimum=0.0, maximum=360.0)
    if centre_ra >= 360.0:
        raise refuse("out_of_range", f"ra_deg must be below 360: {centre_ra}")
    centre_dec = require_float(dec_deg, "dec_deg", minimum=-90.0, maximum=90.0)
    radius = require_float(radius_deg, "radius_deg", minimum=0.0, maximum=180.0)
    if radius <= 0.0:
        raise refuse("out_of_range", f"radius_deg must be positive: {radius}")
    page_limit = require_int(limit, "limit", minimum=1, maximum=MAX_PAGE_SIZE)
    page_offset = require_int(offset, "offset", minimum=0, maximum=10**9)
    judged = resolve_as_of(as_of)
    spec = get_table("targets")
    matched: list[Row] = []
    for candidate in _candidates(store, centre_ra, centre_dec, radius):
        row = {name: candidate[name] for name in spec.column_names()}
        separation = angular_separation_degrees(
            centre_ra, centre_dec, float(row["ra_deg"]), float(row["dec_deg"])
        )
        if separation <= radius + SEPARATION_EPSILON_DEG:
            matched.append({**row, "separation_deg": round(separation, 9)})
    matched.sort(key=lambda row: (float(row["separation_deg"]), str(row["code"])))
    return {
        "table": "targets",
        "as_of": judged,
        "centre_ra_deg": centre_ra,
        "centre_dec_deg": centre_dec,
        "radius_deg": radius,
        "columns": [column.as_row() for column in spec.columns] + [SEPARATION_COLUMN],
        "records": matched[page_offset : page_offset + page_limit],
        "total": len(matched),
        "limit": page_limit,
        "offset": page_offset,
    }
