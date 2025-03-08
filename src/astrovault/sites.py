"""Observatory sites: the physical locations that host telescopes."""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault.declarations_registry import (
    SITE_STATUSES,
    SITE_TRANSITIONS,
)
from astrovault.errors import conflict
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.store import Row, Store
from astrovault.validation_numbers import require_float
from astrovault.validation_text import (
    optional_text,
    require_actor_code,
    require_text,
)

_insert = inserter("sites", "site")


def create_site(
    store: Store,
    *,
    actor: str,
    code: str,
    name: str,
    latitude_deg: float,
    longitude_deg: float,
    elevation_m: float,
    country: str = "",
    timezone: str = "UTC",
    notes: str = "",
) -> Row:
    actor, code = require_actor_code(actor, code)
    values = rc.coded_values(
        code,
        name=require_text(name, "name"),
        country=optional_text(country, "country", max_length=100),
        latitude_deg=require_float(latitude_deg, "latitude_deg", minimum=-90.0, maximum=90.0),
        longitude_deg=require_float(longitude_deg, "longitude_deg", minimum=-180.0, maximum=180.0),
        elevation_m=require_float(elevation_m, "elevation_m", minimum=-500.0, maximum=9000.0),
        timezone=require_text(timezone, "timezone", max_length=64),
        notes=optional_text(notes, "notes"),
    )
    return _insert(store, values, actor, name=values["name"])


def _guard_site_decommission(store: Store, site: Row, status: str) -> None:
    if status != "decommissioned":
        return
    live = store.query_one(
        "SELECT COUNT(*) AS n FROM telescopes WHERE site_code = ? "
        "AND status != 'decommissioned'",
        (site["code"],),
    )
    if live and int(live["n"]) > 0:
        raise conflict(
            "site_has_live_telescopes",
            f"site {site['code']} still hosts {live['n']} non-decommissioned telescope(s)",
        )


def require_live_site(store: Store, site_code: str, purpose: str) -> Row:
    """The site, if it is not decommissioned (telescopes, programs)."""
    site = store.fetch("sites", site_code, "site")
    if site["status"] == "decommissioned":
        raise conflict("site_decommissioned", f"site {site_code} is decommissioned; {purpose}")
    return site


get_site, list_sites, set_site_status = entity_shapes(
    "sites",
    "site",
    SITE_STATUSES,
    SITE_TRANSITIONS,
    ("code", "name", "country"),
    guard=_guard_site_decommission,
)
