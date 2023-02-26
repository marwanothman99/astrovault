"""Telescopes hosted at sites, with aperture and mount rules."""

from __future__ import annotations

from astrovault.declarations import MOUNT_TYPES, TELESCOPE_STATUSES, TELESCOPE_TRANSITIONS
from astrovault.errors import ConflictError
from astrovault.registry_common import check_transition, ensure_absent, list_rows, now_text
from astrovault.store import Row, Store
from astrovault.validation import (
    optional_text,
    parse_date,
    require_actor,
    require_choice,
    require_code,
    require_float,
    require_text,
)


def create_telescope(
    store: Store,
    *,
    actor: str,
    code: str,
    site_code: str,
    name: str,
    aperture_m: float,
    focal_ratio: float,
    mount_type: str,
    commissioned_on: str | None = None,
    notes: str = "",
) -> Row:
    actor = require_actor(actor)
    code = require_code(code)
    site_code = require_code(site_code, "site_code")
    commissioned = (
        parse_date(commissioned_on, "commissioned_on").isoformat() if commissioned_on else None
    )
    values = (
        code,
        site_code,
        require_text(name, "name"),
        require_float(aperture_m, "aperture_m", minimum=0.01, maximum=100.0),
        require_float(focal_ratio, "focal_ratio", minimum=0.5, maximum=100.0),
        require_choice(mount_type, MOUNT_TYPES, "mount_type"),
        commissioned,
        optional_text(notes, "notes"),
    )
    with store.transaction():
        ensure_absent(store, "telescopes", code, "telescope")
        site = store.fetch("sites", site_code, "site")
        if site["status"] == "decommissioned":
            raise ConflictError(
                f"site {site_code} is decommissioned and cannot host new telescopes",
                code="site_decommissioned",
            )
        stamp = now_text()
        store.conn.execute(
            "INSERT INTO telescopes(code, site_code, name, aperture_m, focal_ratio, "
            "mount_type, status, commissioned_on, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'operational', ?, ?, ?, ?)",
            (*values, stamp, stamp),
        )
        store.audit(actor, "telescope.create", "telescope", code, {"site": site_code})
        return store.fetch("telescopes", code, "telescope")


def get_telescope(store: Store, code: str) -> Row:
    return store.fetch("telescopes", require_code(code), "telescope")


def list_telescopes(
    store: Store,
    *,
    status: str | None = None,
    site_code: str | None = None,
    search: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[list[Row], int]:
    if status is not None:
        status = require_choice(status, TELESCOPE_STATUSES, "status")
    extra = "AND (:extra0 IS NULL OR site_code = :extra0)"
    return list_rows(
        store,
        "telescopes",
        status=status,
        search=search,
        search_columns=("code", "name"),
        limit=limit,
        offset=offset,
        extra_where=extra,
        extra_params=(site_code,),
    )


def set_telescope_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    actor = require_actor(actor)
    code = require_code(code)
    status = require_choice(status, TELESCOPE_STATUSES, "status")
    with store.transaction():
        telescope = store.fetch("telescopes", code, "telescope")
        check_transition(str(telescope["status"]), status, TELESCOPE_TRANSITIONS, "telescope")
        if status == "decommissioned":
            mounted = store.query_one(
                "SELECT COUNT(*) AS n FROM instruments WHERE telescope_code = ?",
                (code,),
            )
            if mounted and int(mounted["n"]) > 0:
                raise ConflictError(
                    f"telescope {code} still has {mounted['n']} instrument(s) mounted",
                    code="telescope_has_instruments",
                )
        store.conn.execute(
            "UPDATE telescopes SET status = ?, updated_at = ? WHERE code = ?",
            (status, now_text(), code),
        )
        store.audit(
            actor,
            "telescope.status",
            "telescope",
            code,
            {"from": telescope["status"], "to": status},
        )
        return store.fetch("telescopes", code, "telescope")
