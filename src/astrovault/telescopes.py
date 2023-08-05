"""Telescopes hosted at sites, with aperture, mount, and charging rules.

``hourly_rate`` is a decimal USD amount parsed exactly into integer cents;
the default (no rate given) is 0, meaning the telescope is not charged for.
Allocations and observing runs price their minutes against this rate.
"""

from __future__ import annotations

from astrovault.declarations import MOUNT_TYPES, TELESCOPE_STATUSES, TELESCOPE_TRANSITIONS
from astrovault.errors import ConflictError
from astrovault.registry_common import Page, ensure_absent, list_entities, now_text, set_status
from astrovault.store import Row, Store
from astrovault.validation import (
    optional_text,
    parse_date,
    parse_money_cents,
    require_actor,
    require_choice,
    require_code,
    require_float,
    require_int,
    require_text,
)

MAX_HOURLY_RATE_CENTS = 10_000_000  # $100,000 per hour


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
    hourly_rate: str | None = None,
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
        require_int(
            parse_money_cents(hourly_rate, "hourly_rate") if hourly_rate is not None else 0,
            "hourly_rate_cents",
            minimum=0,
            maximum=MAX_HOURLY_RATE_CENTS,
        ),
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
            "mount_type, status, commissioned_on, hourly_rate_cents, notes, "
            "created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, 'operational', ?, ?, ?, ?, ?)",
            (*values, stamp, stamp),
        )
        store.audit(
            actor,
            "telescope.create",
            "telescope",
            code,
            {"site": site_code, "hourly_rate_cents": values[7]},
        )
        return store.fetch("telescopes", code, "telescope")


def get_telescope(store: Store, code: str) -> Row:
    return store.fetch("telescopes", require_code(code), "telescope")


def list_telescopes(
    store: Store, *, site_code: str | None = None, page: Page | None = None
) -> tuple[list[Row], int]:
    return list_entities(
        store,
        "telescopes",
        statuses=TELESCOPE_STATUSES,
        search_columns=("code", "name"),
        page=page,
        equality=("site_code", site_code),
    )


def _guard_telescope_decommission(store: Store, telescope: Row, status: str) -> None:
    if status != "decommissioned":
        return
    mounted = store.query_one(
        "SELECT COUNT(*) AS n FROM instruments WHERE telescope_code = ?",
        (telescope["code"],),
    )
    if mounted and int(mounted["n"]) > 0:
        raise ConflictError(
            f"telescope {telescope['code']} still has {mounted['n']} instrument(s) mounted",
            code="telescope_has_instruments",
        )


def set_telescope_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    return set_status(
        store,
        actor=actor,
        table="telescopes",
        label="telescope",
        code=code,
        status=status,
        statuses=TELESCOPE_STATUSES,
        transitions=TELESCOPE_TRANSITIONS,
        audit_action="telescope.status",
        guard=_guard_telescope_decommission,
    )


def require_live_telescope(store: Store, code: str) -> Row:
    """Fetch a telescope that may still take work, or raise a typed conflict."""
    telescope = store.fetch("telescopes", code, "telescope")
    if telescope["status"] == "decommissioned":
        raise ConflictError(f"telescope {code} is decommissioned", code="telescope_decommissioned")
    return telescope
