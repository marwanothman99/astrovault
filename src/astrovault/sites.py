"""Observatory sites: the physical locations that host telescopes."""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import SITE_STATUSES, SITE_TRANSITIONS
from astrovault.errors import ConflictError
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
    actor = v.require_actor(actor)
    code = v.require_code(code)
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


def get_site(store: Store, code: str) -> Row:
    return store.fetch("sites", v.require_code(code), "site")


def list_sites(store: Store, page: rc.Page | None = None) -> tuple[list[Row], int]:
    return rc.list_entities(
        store,
        "sites",
        statuses=SITE_STATUSES,
        search_columns=("code", "name", "country"),
        page=page,
    )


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


def set_site_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    return rc.set_status(
        store,
        actor=actor,
        table="sites",
        label="site",
        code=code,
        status=status,
        statuses=SITE_STATUSES,
        transitions=SITE_TRANSITIONS,
        audit_action="site.status",
        guard=_guard_site_decommission,
    )
