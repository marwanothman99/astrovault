"""Telescopes hosted at sites, with aperture, mount, and charging rules.

``hourly_rate`` is a decimal USD amount parsed exactly into integer cents;
the default (no rate given) is 0, meaning the telescope is not charged for.
Allocations and observing runs price their minutes against this rate.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation as v
from astrovault.declarations import MOUNT_TYPES, TELESCOPE_STATUSES, TELESCOPE_TRANSITIONS
from astrovault.errors import ConflictError
from astrovault.store import Row, Store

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
    hourly_rate_cents: int | None = None,
    notes: str = "",
) -> Row:
    actor, code = v.require_actor_code(actor, code)
    site_code = v.require_code(site_code, "site_code")
    commissioned = (
        v.parse_date(commissioned_on, "commissioned_on").isoformat() if commissioned_on else None
    )
    values: dict[str, object] = {
        "code": code,
        "site_code": site_code,
        "name": v.require_text(name, "name"),
        "aperture_m": v.require_float(aperture_m, "aperture_m", minimum=0.01, maximum=100.0),
        "focal_ratio": v.require_float(focal_ratio, "focal_ratio", minimum=0.5, maximum=100.0),
        "mount_type": v.require_choice(mount_type, MOUNT_TYPES, "mount_type"),
        "status": "operational",
        "commissioned_on": commissioned,
        "hourly_rate_cents": v.require_int(
            v.resolve_exact_unit(
                hourly_rate, hourly_rate_cents, v.parse_money_cents, "hourly_rate", default=0
            ),
            "hourly_rate_cents",
            minimum=0,
            maximum=MAX_HOURLY_RATE_CENTS,
        ),
        "notes": v.optional_text(notes, "notes"),
    }
    with store.transaction():
        rc.ensure_absent(store, "telescopes", code, "telescope")
        site = store.fetch("sites", site_code, "site")
        if site["status"] == "decommissioned":
            raise ConflictError(
                f"site {site_code} is decommissioned and cannot host new telescopes",
                code="site_decommissioned",
            )
        rc.insert_row(store, "telescopes", values)
        store.audit(
            actor,
            "telescope.create",
            "telescope",
            code,
            {"site": site_code, "hourly_rate_cents": values["hourly_rate_cents"]},
        )
        return store.fetch("telescopes", code, "telescope")


def get_telescope(store: Store, code: str) -> Row:
    return store.fetch("telescopes", v.require_code(code), "telescope")


def list_telescopes(
    store: Store, *, site_code: str | None = None, page: rc.Page | None = None
) -> tuple[list[Row], int]:
    return rc.list_entities(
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
        "SELECT COUNT(*) AS n FROM instruments WHERE telescope_code = ?", (telescope["code"],)
    )
    if mounted and int(mounted["n"]) > 0:
        raise ConflictError(
            f"telescope {telescope['code']} still has {mounted['n']} instrument(s) mounted",
            code="telescope_has_instruments",
        )


def set_telescope_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    return rc.set_status(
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
