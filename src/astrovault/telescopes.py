"""Telescopes hosted at sites, with aperture, mount, and charging rules.

``hourly_rate`` is a decimal USD amount parsed exactly into integer cents;
the default (no rate given) is 0, meaning the telescope is not charged for.
Allocations and observing runs price their minutes against this rate.

A telescope is also the home optic train for its mirrors and the
scope an enclosure or image-quality reading may name; both checks
that a named telescope belongs to the stated site go through
``require_telescope_at_site`` here, so the conflict code and
message cannot drift between surfaces.
"""

from __future__ import annotations

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault.errors import conflict
from astrovault.registry_shapes import entity_shapes, inserter
from astrovault.registry_write import coded_values
from astrovault.sites import require_live_site
from astrovault.store import Row, Store
from astrovault.validation_dates import parse_date
from astrovault.vocab_registry import MOUNT_TYPES, TELESCOPE_STATUSES, TELESCOPE_TRANSITIONS

MAX_HOURLY_RATE_CENTS = 10_000_000  # $100,000 per hour


_insert = inserter("telescopes", "telescope")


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
    actor, code = vt.require_actor_code(actor, code)
    site_code = vt.require_code(site_code, "site_code")
    commissioned = (
        parse_date(commissioned_on, "commissioned_on").isoformat() if commissioned_on else None
    )
    values = coded_values(
        code,
        status="operational",
        name=vt.require_text(name, "name"),
        site_code=site_code,
        aperture_m=vn.require_float(aperture_m, "aperture_m", minimum=0.01, maximum=100.0),
        focal_ratio=vn.require_float(focal_ratio, "focal_ratio", minimum=0.5, maximum=100.0),
        mount_type=vt.require_choice(mount_type, MOUNT_TYPES, "mount_type"),
        commissioned_on=commissioned,
        hourly_rate_cents=vn.require_int(
            vn.resolve_exact_unit(
                hourly_rate, hourly_rate_cents, vn.parse_money_cents, "hourly_rate", default=0
            ),
            "hourly_rate_cents",
            minimum=0,
            maximum=MAX_HOURLY_RATE_CENTS,
        ),
        notes=vt.optional_text(notes, "notes"),
    )
    with store.transaction():
        require_live_site(store, site_code, "it cannot host new telescopes")
        return _insert(
            store, values, actor, site=site_code, hourly_rate_cents=values["hourly_rate_cents"]
        )


def _guard_telescope_decommission(store: Store, telescope: Row, status: str) -> None:
    if status != "decommissioned":
        return
    mounted = store.query_one(
        "SELECT COUNT(*) AS n FROM instruments WHERE telescope_code = ?", (telescope["code"],)
    )
    if mounted and int(mounted["n"]) > 0:
        raise conflict(
            "telescope_has_instruments",
            f"telescope {telescope['code']} still has {mounted['n']} instrument(s) mounted",
        )


get_telescope, list_telescopes, set_telescope_status = entity_shapes(
    "telescopes",
    "telescope",
    TELESCOPE_STATUSES,
    TELESCOPE_TRANSITIONS,
    ("code", "name"),
    equality_column="site_code",
    guard=_guard_telescope_decommission,
)


def require_telescope_at_site(store: Store, site_code: str, telescope_code: str) -> Row:
    """Fetch a telescope, refusing one hosted at a different site.

    Enclosures and image-quality readings both scope a telescope to
    its site; sharing the check keeps the conflict code and message
    identical whichever surface the operator used.
    """
    telescope = store.fetch("telescopes", telescope_code, "telescope")
    if telescope["site_code"] != site_code:
        raise conflict(
            "telescope_site_mismatch",
            f"telescope {telescope_code} is at {telescope['site_code']}, not {site_code}",
        )
    return telescope


def require_live_telescope(store: Store, code: str) -> Row:
    """Fetch a telescope that may still take work, or raise a typed conflict."""
    telescope = store.fetch("telescopes", code, "telescope")
    if telescope["status"] == "decommissioned":
        raise conflict("telescope_decommissioned", f"telescope {code} is decommissioned")
    return telescope
