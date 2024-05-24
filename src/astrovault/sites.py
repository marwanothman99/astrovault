"""Observatory sites: the physical locations that host telescopes."""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import SITE_STATUSES, SITE_TRANSITIONS
from astrovault.errors import ConflictError
from astrovault.registry_shapes import getter, lister, status_setter
from astrovault.store import Row, Store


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
    actor, code = v.require_actor_code(actor, code)
    values: dict[str, object] = {
        "code": code,
        "name": v.require_text(name, "name"),
        "country": v.optional_text(country, "country", max_length=100),
        "latitude_deg": v.require_float(latitude_deg, "latitude_deg", minimum=-90.0, maximum=90.0),
        "longitude_deg": v.require_float(
            longitude_deg, "longitude_deg", minimum=-180.0, maximum=180.0
        ),
        "elevation_m": v.require_float(elevation_m, "elevation_m", minimum=-500.0, maximum=9000.0),
        "timezone": v.require_text(timezone, "timezone", max_length=64),
        "status": "active",
        "notes": v.optional_text(notes, "notes"),
    }
    with store.transaction():
        rc.ensure_absent(store, "sites", code, "site")
        rc.insert_row(store, "sites", values)
        store.audit(actor, "site.create", "site", code, {"name": values["name"]})
        return store.fetch("sites", code, "site")


get_site = getter("sites", "site")


list_sites = lister("sites", SITE_STATUSES, ("code", "name", "country"))


def _guard_site_decommission(store: Store, site: Row, status: str) -> None:
    if status != "decommissioned":
        return
    live = store.query_one(
        "SELECT COUNT(*) AS n FROM telescopes WHERE site_code = ? "
        "AND status != 'decommissioned'",
        (site["code"],),
    )
    if live and int(live["n"]) > 0:
        raise ConflictError(
            f"site {site['code']} still hosts {live['n']} non-decommissioned telescope(s)",
            code="site_has_live_telescopes",
        )


set_site_status = status_setter(
    "sites", "site", SITE_STATUSES, SITE_TRANSITIONS, guard=_guard_site_decommission
)
