"""Observatory sites: the physical locations that host telescopes."""

from __future__ import annotations

from astrovault.declarations import SITE_STATUSES, SITE_TRANSITIONS
from astrovault.errors import ConflictError
from astrovault.registry_common import check_transition, ensure_absent, list_rows, now_text
from astrovault.store import Row, Store
from astrovault.validation import (
    optional_text,
    require_actor,
    require_choice,
    require_code,
    require_float,
    require_text,
)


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
    actor = require_actor(actor)
    code = require_code(code)
    values = (
        code,
        require_text(name, "name"),
        optional_text(country, "country", max_length=100),
        require_float(latitude_deg, "latitude_deg", minimum=-90.0, maximum=90.0),
        require_float(longitude_deg, "longitude_deg", minimum=-180.0, maximum=180.0),
        require_float(elevation_m, "elevation_m", minimum=-500.0, maximum=9000.0),
        require_text(timezone, "timezone", max_length=64),
        optional_text(notes, "notes"),
    )
    with store.transaction():
        ensure_absent(store, "sites", code, "site")
        stamp = now_text()
        store.conn.execute(
            "INSERT INTO sites(code, name, country, latitude_deg, longitude_deg, "
            "elevation_m, timezone, status, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?)",
            (*values, stamp, stamp),
        )
        store.audit(actor, "site.create", "site", code, {"name": values[1]})
        return store.fetch("sites", code, "site")


def get_site(store: Store, code: str) -> Row:
    return store.fetch("sites", require_code(code), "site")


def list_sites(
    store: Store,
    *,
    status: str | None = None,
    search: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    if status is not None:
        status = require_choice(status, SITE_STATUSES, "status")
    return list_rows(
        store,
        "sites",
        status=status,
        search=search,
        search_columns=("code", "name", "country"),
        limit=limit,
        offset=offset,
    )


def set_site_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    actor = require_actor(actor)
    code = require_code(code)
    status = require_choice(status, SITE_STATUSES, "status")
    with store.transaction():
        site = store.fetch("sites", code, "site")
        check_transition(str(site["status"]), status, SITE_TRANSITIONS, "site")
        if status == "decommissioned":
            live = store.query_one(
                "SELECT COUNT(*) AS n FROM telescopes WHERE site_code = ? "
                "AND status != 'decommissioned'",
                (code,),
            )
            if live and int(live["n"]) > 0:
                raise ConflictError(
                    f"site {code} still hosts {live['n']} non-decommissioned telescope(s)",
                    code="site_has_live_telescopes",
                )
        store.conn.execute(
            "UPDATE sites SET status = ?, updated_at = ? WHERE code = ?",
            (status, now_text(), code),
        )
        store.audit(actor, "site.status", "site", code, {"from": site["status"], "to": status})
        return store.fetch("sites", code, "site")
