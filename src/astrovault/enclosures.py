"""Enclosures: domes, roll-offs, clamshells, and their event log.

Shutter state is derived from ``enclosure_events``, never stored: the
latest ``open``/``close`` decides (``unknown`` before either), and an
active fault is a ``fault`` with no later ``cleared``. Events must be
recorded in time order per enclosure so the derivation is unambiguous.

Opening is the safety-critical move and is gated three ways: the
enclosure must be operational with no active fault, no safety interlock
covering its site or telescope may be engaged, and environmental
conditions at the event instant must not be unsafe (``unknown``
conditions — no fresh reading — do not block, matching run starts: a
dead weather station must not silently ground the network, and the
evaluation status rides in the response). Closing is never gated by
interlocks, conditions, fault, or status: getting a shutter shut is
always the safe direction. Rotating requires an open shutter.
Open-air enclosures have no shutter and refuse open/close/rotate.

An enclosure may name the telescope it houses; that telescope
must belong to the enclosure's site, checked through the shared
``telescopes.require_telescope_at_site`` so the conflict reads
the same as the image-quality scope check. A shuttered enclosure
needs a positive slew rate, because a dome that cannot rotate
cannot follow the telescope it shelters.
"""

from __future__ import annotations

from astrovault import registry_common as rc
from astrovault import validation_text as vt
from astrovault import vocab_facilities as vfac
from astrovault.errors import refuse
from astrovault.facility_common import system_values, validate_system
from astrovault.registry_shapes import inserter, like_extra, query_lister
from astrovault.store import Row, Store
from astrovault.telescopes import require_telescope_at_site
from astrovault.validation_numbers import require_int

_insert = inserter("enclosures", "enclosure")

# Derived state columns, computed set-based from the event log so get,
# list, and facility readiness all read the same derivation.
ENCLOSURE_SELECT = (
    "e.*, "
    "(SELECT ev.event FROM enclosure_events ev WHERE ev.enclosure_code = e.code "
    "AND ev.event IN ('open', 'close') ORDER BY ev.occurred_at DESC, ev.id DESC "
    "LIMIT 1) AS last_shutter_event, "
    "(SELECT ev.event FROM enclosure_events ev WHERE ev.enclosure_code = e.code "
    "AND ev.event IN ('fault', 'cleared') "
    "ORDER BY ev.occurred_at DESC, ev.id DESC LIMIT 1) AS last_fault_event, "
    "(SELECT ev.azimuth_milli_deg FROM enclosure_events ev "
    "WHERE ev.enclosure_code = e.code AND ev.azimuth_milli_deg IS NOT NULL "
    "ORDER BY ev.occurred_at DESC, ev.id DESC LIMIT 1) AS current_azimuth_milli_deg, "
    "(SELECT ev.event FROM enclosure_events ev WHERE ev.enclosure_code = e.code "
    "ORDER BY ev.occurred_at DESC, ev.id DESC LIMIT 1) AS last_event, "
    "(SELECT MAX(ev.occurred_at) FROM enclosure_events ev "
    "WHERE ev.enclosure_code = e.code) AS last_event_at"
)


def enrich_enclosure(row: Row) -> Row:
    """Attach derived shutter/fault state to one enclosure row."""
    shutter = row.pop("last_shutter_event", None)
    fault = row.pop("last_fault_event", None)
    if row["kind"] == "open-air":
        row["shutter_state"] = "open-air"
    else:
        row["shutter_state"] = {"open": "open", "close": "closed"}.get(shutter, "unknown")
    row["fault_active"] = fault == "fault"
    return row


def create_enclosure(
    store: Store,
    *,
    actor: str,
    code: str,
    site_code: str,
    kind: str,
    slew_rate_milli_deg_per_sec: int,
    telescope_code: str | None = None,
    notes: str = "",
) -> Row:
    actor, code, site_code, kind = validate_system(
        actor, code, site_code, kind, vfac.ENCLOSURE_KINDS
    )
    telescope_code = vt.optional_code(telescope_code, "telescope_code")
    slew = require_int(
        slew_rate_milli_deg_per_sec,
        "slew_rate_milli_deg_per_sec",
        minimum=0,
        maximum=vfac.ENCLOSURE_MAX_SLEW_MILLI_DEG_PER_SEC,
    )
    if kind in vfac.ENCLOSURE_SHUTTER_KINDS and slew < 1:
        raise refuse(
            "invalid_slew_rate",
            f"a {kind} enclosure needs a positive slew rate: {slew}",
        )
    values = system_values(
        code,
        notes,
        site_code=site_code,
        telescope_code=telescope_code,
        kind=kind,
        slew_rate_milli_deg_per_sec=slew,
    )
    with store.transaction():
        store.fetch("sites", site_code, "site")
        if telescope_code is not None:
            require_telescope_at_site(store, site_code, telescope_code)
        _insert(store, values, actor, site=site_code, kind=kind)
    return get_enclosure(store, code)


def get_enclosure(store: Store, code: str) -> Row:
    code = vt.require_code(code)
    store.fetch("enclosures", code, "enclosure")
    row = store.query_one(
        """
        SELECT e.*,
    (SELECT ev.event FROM enclosure_events ev WHERE ev.enclosure_code = e.code
     AND ev.event IN ('open', 'close') ORDER BY ev.occurred_at DESC, ev.id DESC
     LIMIT 1) AS last_shutter_event,
    (SELECT ev.event FROM enclosure_events ev WHERE ev.enclosure_code = e.code
     AND ev.event IN ('fault', 'cleared')
     ORDER BY ev.occurred_at DESC, ev.id DESC LIMIT 1) AS last_fault_event,
    (SELECT ev.azimuth_milli_deg FROM enclosure_events ev
     WHERE ev.enclosure_code = e.code AND ev.azimuth_milli_deg IS NOT NULL
     ORDER BY ev.occurred_at DESC, ev.id DESC LIMIT 1) AS current_azimuth_milli_deg,
    (SELECT ev.event FROM enclosure_events ev WHERE ev.enclosure_code = e.code
     ORDER BY ev.occurred_at DESC, ev.id DESC LIMIT 1) AS last_event,
    (SELECT MAX(ev.occurred_at) FROM enclosure_events ev
     WHERE ev.enclosure_code = e.code) AS last_event_at
        FROM enclosures e WHERE e.code = ?
        """,
        (code,),
    )
    assert row is not None  # noqa: S101 - existence checked above
    return enrich_enclosure(row)


list_enclosures = query_lister(
    ENCLOSURE_SELECT,
    "FROM enclosures e",
    "e.code",
    {
        "site_code": ("e.site_code", None),
        "telescope_code": ("e.telescope_code", None),
        "kind": ("e.kind", vfac.ENCLOSURE_KINDS),
        "status": ("e.status", vfac.FACILITY_STATUSES),
    },
    enrich=enrich_enclosure,
    extra=like_extra("e.code"),
)


def set_enclosure_status(store: Store, *, actor: str, code: str, status: str) -> Row:
    rc.set_status(
        store,
        actor=actor,
        table="enclosures",
        label="enclosure",
        code=code,
        status=status,
        statuses=vfac.FACILITY_STATUSES,
        transitions=vfac.FACILITY_TRANSITIONS,
        audit_action="enclosure.status",
    )
    return get_enclosure(store, code)


def enclosure_rows(store: Store, site_code: str) -> list[Row]:
    """Every enclosure at one site with derived state (readiness)."""
    rows = store.query(
        """
        SELECT e.*,
    (SELECT ev.event FROM enclosure_events ev WHERE ev.enclosure_code = e.code
     AND ev.event IN ('open', 'close') ORDER BY ev.occurred_at DESC, ev.id DESC
     LIMIT 1) AS last_shutter_event,
    (SELECT ev.event FROM enclosure_events ev WHERE ev.enclosure_code = e.code
     AND ev.event IN ('fault', 'cleared')
     ORDER BY ev.occurred_at DESC, ev.id DESC LIMIT 1) AS last_fault_event,
    (SELECT ev.azimuth_milli_deg FROM enclosure_events ev
     WHERE ev.enclosure_code = e.code AND ev.azimuth_milli_deg IS NOT NULL
     ORDER BY ev.occurred_at DESC, ev.id DESC LIMIT 1) AS current_azimuth_milli_deg,
    (SELECT ev.event FROM enclosure_events ev WHERE ev.enclosure_code = e.code
     ORDER BY ev.occurred_at DESC, ev.id DESC LIMIT 1) AS last_event,
    (SELECT MAX(ev.occurred_at) FROM enclosure_events ev
     WHERE ev.enclosure_code = e.code) AS last_event_at
        FROM enclosures e WHERE e.site_code = ? ORDER BY e.code
        """,
        (site_code,),
    )
    return [enrich_enclosure(row) for row in rows]
