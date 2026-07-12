"""Mirrors: registry, reflectivity degradation, and recoat planning.

A mirror belongs to one telescope (its home optic train) and starts
``stored``; installation, removal, coating, cleaning, and inspection
are events (``mirror_events``, ``cleanings``), and retirement is its
own audited step, so the stored status can never drift from the log
that produced it. ``reflectivity_bps`` is the measured fresh
reflectivity on ``coated_on``; the predicted reflectivity on a later
date subtracts the coating type's declared linear degradation (basis
points per calendar month, pro-rated by the exact fraction of the
current month elapsed, loss floored to whole basis points — see
``vocab_optics``). Cleaning and inspection measurements are recorded
against that prediction; they do not rewrite the fresh baseline,
because a cleaning gain is not a new coating.

Forecasts and the recoat-due report live in ``mirror_reports``; the
pure degradation arithmetic lives in ``mirror_model``.

Registration refuses a measured fresh reflectivity above the
coating type's declared cap, a diameter outside the declared
milli-metre bounds, and a telescope that is not live, because each
of those is a recording error that would poison every later
prediction. There is deliberately no generic status command for
mirrors: status moves only through the event verbs, cleaning, and
retirement, so an operator cannot seat a second primary by editing
a field. Listing filters by telescope, role, coating, and
substrate, and every row carries its predicted reflectivity, coat
age, and recoat-due date as of the requested date, which makes the
list itself the quarterly recoat-planning view.
"""

from __future__ import annotations

from datetime import date

from astrovault import validation_numbers as vn
from astrovault import validation_text as vt
from astrovault import vocab_optics as vo
from astrovault.errors import state
from astrovault.mirror_model import (
    predicted_reflectivity_bps,
    recoat_due_on,
    require_reflectivity_within_cap,
)
from astrovault.registry_shapes import inserter, read_shapes
from astrovault.registry_write import coded_values, update_row
from astrovault.store import Row, Store
from astrovault.telescopes import require_live_telescope
from astrovault.validation_dates import parse_as_of_date, parse_date, utc_now

_insert = inserter("mirrors", "mirror")


def enrich_mirror(row: Row, as_of: date | None = None) -> Row:
    """Attach diameter text, coating model figures, and recoat state."""
    coated_on = parse_date(str(row["coated_on"]), "coated_on")
    moment = as_of or utc_now().date()
    # A coating dated in the future has not begun to degrade.
    judged = max(moment, coated_on)
    predicted = predicted_reflectivity_bps(
        int(row["reflectivity_bps"]), str(row["coating"]), coated_on, judged
    )
    row["diameter_m"] = vn.format_milli(int(row["diameter_milli_m"]))
    row["fresh_cap_bps"] = vo.COATING_FRESH_CAP_BPS[str(row["coating"])]
    row["degradation_bps_per_month"] = vo.COATING_DEGRADATION_BPS_PER_MONTH[str(row["coating"])]
    row["predicted_reflectivity_bps"] = predicted
    row["predicted_as_of"] = moment.isoformat()
    row["coating_age_days"] = max(0, (moment - coated_on).days)
    row["recoat_threshold_bps"] = vo.MIRROR_DEFAULT_RECOAT_THRESHOLD_BPS
    row["recoat_due"] = (
        row["status"] in ("installed", "stored")
        and predicted < vo.MIRROR_DEFAULT_RECOAT_THRESHOLD_BPS
    )
    row["recoat_due_on"] = recoat_due_on(
        int(row["reflectivity_bps"]),
        str(row["coating"]),
        coated_on,
        vo.MIRROR_DEFAULT_RECOAT_THRESHOLD_BPS,
    ).isoformat()
    return row


def create_mirror(
    store: Store,
    *,
    actor: str,
    code: str,
    telescope_code: str,
    role: str,
    substrate: str,
    coating: str,
    coated_on: str,
    reflectivity_bps: int,
    diameter_m: str | int | None = None,
    diameter_milli_m: int | None = None,
    notes: str = "",
) -> Row:
    actor, code = vt.require_actor_code(actor, code)
    telescope_code = vt.require_code(telescope_code, "telescope_code")
    role = vt.require_choice(role, vo.MIRROR_ROLES, "role")
    substrate = vt.require_choice(substrate, vo.MIRROR_SUBSTRATES, "substrate")
    coating = vt.require_choice(coating, vo.MIRROR_COATINGS, "coating")
    coated = parse_date(coated_on, "coated_on")
    reflectivity = require_reflectivity_within_cap(
        coating,
        vn.require_int(reflectivity_bps, "reflectivity_bps", minimum=1, maximum=10_000),
        "reflectivity_bps",
    )
    values = coded_values(
        code,
        status="stored",
        telescope_code=telescope_code,
        role=role,
        diameter_milli_m=vn.parse_exact_bounded(
            diameter_m,
            diameter_milli_m,
            vn.parse_decimal_milli,
            "diameter_m",
            minimum=vo.MIRROR_MIN_DIAMETER_MILLI_M,
            maximum=vo.MIRROR_MAX_DIAMETER_MILLI_M,
        ),
        substrate=substrate,
        coating=coating,
        coated_on=coated.isoformat(),
        reflectivity_bps=reflectivity,
        notes=vt.optional_text(notes, "notes"),
    )
    with store.transaction():
        require_live_telescope(store, telescope_code)
        _insert(store, values, actor, telescope=telescope_code, role=role, coating=coating)
    return get_mirror(store, code)


def get_mirror(store: Store, code: str, as_of: str | None = None) -> Row:
    row = store.fetch("mirrors", vt.require_code(code), "mirror")
    return enrich_mirror(row, parse_as_of_date(as_of) if as_of else None)


_read_get, list_mirrors = read_shapes(
    "mirrors",
    "mirror",
    vo.MIRROR_STATUSES,
    ("code", "notes"),
    enrich=enrich_mirror,
    filters=(
        ("telescope_code", None),
        ("role", vo.MIRROR_ROLES),
        ("coating", vo.MIRROR_COATINGS),
        ("substrate", vo.MIRROR_SUBSTRATES),
    ),
)


def retire_mirror(store: Store, *, actor: str, code: str, reason: str = "") -> Row:
    """Retire a stored or in-coating mirror; installed must be removed."""
    actor, code = vt.require_actor_code(actor, code)
    reason = vt.optional_text(reason, "reason")
    with store.transaction():
        mirror = store.fetch("mirrors", code, "mirror")
        if mirror["status"] == "installed":
            raise state(
                "mirror_installed",
                f"mirror {code} is installed on {mirror['telescope_code']}; "
                "remove it before retiring",
            )
        if mirror["status"] == "retired":
            raise state("mirror_already_retired", f"mirror {code} is already retired")
        update_row(store, "mirrors", code, status="retired")
        store.audit_action(actor, "mirror.retire", code, reason=reason)
    return get_mirror(store, code)
